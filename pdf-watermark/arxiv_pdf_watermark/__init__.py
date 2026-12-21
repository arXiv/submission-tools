"""Adding the watermark string to the PDF file.

The watermark is a short, vertical (rotated 90°) line of text placed in the
left margin of the first page, optionally hyperlinked.

Implementation notes:
    The work is split between two non-restrictively-licensed libraries:

    * ``pdf_oxide`` (MIT/Apache) builds the watermark text as a small,
      single-page PDF -- handling base-14 *and* embedded/subsetted custom fonts
      -- and renders pages so we can measure the true glyph extent and decide
      whether the watermark should sit on top of or beneath existing content.
    * ``pikepdf`` (MPL-2.0) composites that watermark page onto the first page
      of the source PDF as a rotated Form XObject, adds the optional URI link,
      and writes the result.
"""

import collections
import contextlib
import io
import logging
import pathlib
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pdf_oxide
import pikepdf
from PIL import Image, ImageChops

logger = logging.getLogger(__name__)

Watermark = collections.namedtuple("Watermark", ["text", "link"])

# Generous default: normal watermarking finishes in well under a second.
DEFAULT_WATERMARK_TIMEOUT = 60.0

# Name under which a custom font is registered with pdf_oxide and referenced
# from the watermark page's content stream.
_WATERMARK_FONT_NAME = "ArxivWatermarkFont"

# Right edge (PDF points, distance from the left paper edge) of the vertical
# watermark band. Glyphs extend left from here; the band is centered vertically.
_BAND_RIGHT = 32.0

# Resolution used to measure the true glyph extent of the rendered watermark.
_INK_DPI = 150

# Largest image (width x height pixels) page 1 may carry for the band render in
# _watermark_should_overlay. pdf_oxide decodes every image at full size before
# scaling it into the 72 dpi render, at about 11 bytes a pixel at peak, so one
# 82-megapixel JPEG in an 18 MB PDF needs ~1 GB and aborts a memory-capped
# caller (arXiv's publish file-operations stamps in a child limited to 1 GiB).
# Past this the render is skipped and the watermark goes on top, as when the
# analysis fails. Of 2650 PDFs announced on 2026-10-15, 5 had a larger page-1
# image, and the render put the watermark on top for all 5 anyway.
_RENDER_MAX_IMAGE_PIXELS = 25_000_000

# Fallback font embedded when the caller passes no custom font. A *self-contained*
# face is mandatory for reproducible output (see _build_watermark_overlay): the
# base-14 "Times-Roman" has no font program, so pdf_oxide would rasterize the
# glyph-extent measurement with whatever font it finds on the host, making the
# stamp placement differ from machine to machine. Nimbus Roman is URW's
# metrically-Times-compatible face (the Ghostscript default Times substitute),
# licensed AGPL-3.0-only WITH PS-or-PDF-font-exception-20170817, which permits
# embedding and redistribution. See fonts/LICENSE.
_BUNDLED_FONT = Path(__file__).resolve().parent / "fonts" / "NimbusRoman-Regular.otf"


class WatermarkError(Exception):
    """Custom exception for watermark errors."""

    pass


class WatermarkFileTypeError(WatermarkError):
    """Exception raised for unsupported file types."""

    pass


class WatermarkTimeout(WatermarkError):
    """Raised when watermarking does not finish within its time budget."""

    pass


def hex_to_rgbf(hex_color: str) -> tuple[float, float, float]:
    """
    Convert a hex color string to tuple of floats.

    Convert a hex color string (e.g., '#4ba36c' or '4ba36c') to
    a tuple of floats (R, G, B) in the range 0.0 - 1.0.
    """
    # Remove '#' if present
    hex_color = hex_color.lstrip("#")

    # Validate length
    if len(hex_color) != 6:
        raise ValueError("Hex color must be 6 characters long.")

    # Convert hex to integer RGB values
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)

    # Convert to floats between 0 and 1
    return r / 255.0, g / 255.0, b / 255.0


@contextlib.contextmanager
def _quiet_pdf_oxide_logs() -> Iterator[None]:
    """Silence pdf_oxide's benign parse-recovery warnings while reading a PDF.

    Third-party PDFs routinely trip warnings such as "Dictionary used where
    Stream expected, treating as empty stream" on the ``pdf_oxide`` logger; the
    library recovers fine. Raise that logger to ERROR for the duration so we do
    not spam logs, then restore the previous level.
    """
    pdf_oxide_logger = logging.getLogger("pdf_oxide")
    previous = pdf_oxide_logger.level
    pdf_oxide_logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        pdf_oxide_logger.setLevel(previous)


def _render_page_rgb(doc: "pdf_oxide.PdfDocument", page_index: int, dpi: int) -> Image.Image:
    """Render a page to an RGB Pillow image (pdf_oxide renders onto a white canvas)."""
    pixmap = doc.render_pixmap(page_index, dpi=dpi)
    return Image.frombytes("RGBA", (pixmap.width, pixmap.height), pixmap.data).convert("RGB")


def _build_watermark_overlay(
    text: str,
    fsize: float,
    rgb: tuple[float, float, float],
    font_file: str | None,
) -> tuple[bytes, tuple[float, float, float, float]]:
    """Build a single-page PDF holding the watermark text laid out horizontally.

    Returns the PDF bytes and the glyphs' true bounding box ``(x0, y0, x1, y1)``
    in PDF points. The caller rotates and positions this page when compositing
    it onto the source PDF; the bounding box lets it center the text exactly,
    independent of the (possibly custom) font's metrics.
    """
    # pdf_oxide's text measurement only knows base-14 metrics, so it is just a
    # rough size hint here; the page is made generously wide so even a wider
    # custom face is never clipped by the Form XObject bounding box.
    approx = pdf_oxide.DocumentBuilder().page(10.0, fsize * 1.6).font("Times-Roman", fsize).measure(text)
    page_width = max(approx, 1.0) * 2.0 + 4.0 * fsize
    page_height = fsize * 1.8
    baseline = 0.4 * fsize

    # Without a caller-supplied font, embed the bundled Nimbus Roman rather than
    # the base-14 "Times-Roman": the latter has no font program, so the ink
    # measurement below would be rasterized with an arbitrary host font and the
    # stamp would land in a slightly different place on every machine. Always
    # embedding a self-contained face keeps the output byte-reproducible and
    # makes the stamp render identically in every PDF viewer.
    if not font_file:
        font_file = str(_BUNDLED_FONT)

    builder = pdf_oxide.DocumentBuilder()
    # Use the font file stem as the recorded PostScript name (pdf_oxide does not
    # reliably parse it from the face) and subset on build().
    embedded = pdf_oxide.EmbeddedFont.from_bytes(Path(font_file).read_bytes(), Path(font_file).stem)
    font_name = _WATERMARK_FONT_NAME
    builder.register_embedded_font(font_name, embedded)

    page = builder.page(page_width, page_height)
    page.font(font_name, fsize).at(0.0, baseline).inline_color(rgb[0], rgb[1], rgb[2], text)
    overlay_pdf = bytes(page.done().build())

    # pdf_oxide's inline_color() lays down the glyphs but emits no fill-color
    # operator, so the text falls back to the default black. Relying on the
    # graphics state inherited from the `Do` invocation does not help either --
    # pdf_oxide's own renderer ignores inherited fill color inside Form
    # XObjects. Bake the color into the overlay's content stream so it renders
    # identically in every viewer.
    overlay_pdf = _inject_fill_color(overlay_pdf, rgb)

    # Measure the actual drawn extent by rendering and finding the non-background
    # bounding box. This is font-agnostic and exact, unlike base-14 metrics.
    scale = _INK_DPI / 72.0
    with _quiet_pdf_oxide_logs():
        image = _render_page_rgb(pdf_oxide.PdfDocument.from_bytes(overlay_pdf), 0, _INK_DPI)
    background = Image.new("RGB", image.size, image.getpixel((0, 0)))
    bbox = ImageChops.difference(image, background).getbbox()
    if bbox is None:
        # Nothing visible was drawn (e.g. whitespace-only text); use a thin box.
        ink = (0.0, 0.0, max(approx, 1.0), fsize)
    else:
        ink = (bbox[0] / scale, bbox[1] / scale, bbox[2] / scale, bbox[3] / scale)
    return overlay_pdf, ink


def _inject_fill_color(overlay_pdf: bytes, rgb: tuple[float, float, float]) -> bytes:
    """Prepend a fill-color (``r g b rg``) operator to the overlay content stream.

    pdf_oxide's ``inline_color`` does not currently emit a color operator, so the
    watermark glyphs would otherwise render in the default black. Prepending the
    fill color makes the color intrinsic to the watermark page instead of relying
    on inherited graphics state (which pdf_oxide's renderer ignores for Form
    XObjects). pikepdf's save is deterministic, so this keeps output reproducible.
    """
    with pikepdf.open(io.BytesIO(overlay_pdf)) as doc:
        page = pikepdf.Page(doc.pages[0])
        color_op = f"{rgb[0]:.4f} {rgb[1]:.4f} {rgb[2]:.4f} rg\n".encode()
        page.contents_add(color_op, prepend=True)
        out = io.BytesIO()
        doc.save(out)
        return out.getvalue()


def _band_pixels(
    doc: "pdf_oxide.PdfDocument", band: tuple[float, float, float, float], size: tuple[int, int]
) -> tuple[int, int, int, int]:
    """Return ``band`` (PDF points on page 0) as a pixel box within the render of page 0 of ``size``.

    pdf_oxide (from 0.3.78) renders the displayed area -- the crop box clipped
    to the media box -- turned clockwise by /Rotate, and scales a page down that
    would exceed its render budget; so neither the media box origin nor one
    pixel per point at 72 dpi can be assumed. The box is clipped to the image:
    a part of the band the page does not display is not looked at.
    """

    def normalized(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = (float(v) for v in box)
        return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)

    mx0, my0, mx1, my1 = normalized(doc.page_media_box(0))
    crop = doc.page_crop_box(0)
    x0, y0, x1, y1 = normalized(crop) if crop else (mx0, my0, mx1, my1)
    x0, y0, x1, y1 = max(x0, mx0), max(y0, my0), min(x1, mx1), min(y1, my1)
    if x1 <= x0 or y1 <= y0:  # a crop box that misses the media box shows the media box
        x0, y0, x1, y1 = mx0, my0, mx1, my1
    rotation = doc.page_rotation(0) % 360
    width, height = size
    turned = rotation in (90, 270)
    sx = width / ((y1 - y0) if turned else (x1 - x0))
    sy = height / ((x1 - x0) if turned else (y1 - y0))

    def to_pixels(x: float, y: float) -> tuple[float, float]:  # (x right, y down)
        if rotation == 90:
            return (y - y0) * sx, (x - x0) * sy
        if rotation == 180:
            return (x1 - x) * sx, (y - y0) * sy
        if rotation == 270:
            return (y1 - y) * sx, (x1 - x) * sy
        return (x - x0) * sx, (y1 - y) * sy

    (u0, v0), (u1, v1) = to_pixels(band[0], band[1]), to_pixels(band[2], band[3])
    return (
        max(0, min(int(min(u0, u1)), width)),
        max(0, min(int(min(v0, v1)), height)),
        max(0, min(int(max(u0, u1)) + 1, width)),
        max(0, min(int(max(v0, v1)) + 1, height)),
    )


def _largest_image_pixels(page: pikepdf.Page) -> int:
    """Return width x height of the largest image XObject on ``page``, inside Form XObjects too.

    Reads only the image dictionaries, never the image data. Malformed resources
    end the search with what was found so far, which leaves the decision to the
    band render and its own fallback.

    Each XObject and each shared Resources dictionary is read once: LibreOffice
    gives every Form the page's own Resources, so reading it again per Form was
    quadratic (12052 Forms, 149M steps, 185 s for arXiv submission 8363609).
    """
    largest = 0
    todo: list[pikepdf.Object] = [page.resources]
    seen: set[tuple[int, int]] = set()
    try:
        while todo:
            resources = todo.pop()
            if resources.is_indirect:
                if resources.objgen in seen:
                    continue
                seen.add(resources.objgen)
            xobjects = resources.get("/XObject")
            if not isinstance(xobjects, pikepdf.Dictionary):
                continue
            for _name, xobject in xobjects.items():
                if not isinstance(xobject, pikepdf.Stream) or xobject.objgen in seen:
                    continue
                seen.add(xobject.objgen)
                subtype = xobject.get("/Subtype")
                if subtype == pikepdf.Name.Image:
                    largest = max(largest, int(xobject.Width) * int(xobject.Height))
                elif subtype == pikepdf.Name.Form and isinstance(xobject.get("/Resources"), pikepdf.Dictionary):
                    todo.append(xobject.Resources)
    except Exception as exc:
        logger.debug("Could not read the page's image sizes: %s", exc)
    return largest


def _watermark_should_overlay(in_pdf: pathlib.Path | str, band: tuple[float, float, float, float]) -> bool:
    """Decide whether to draw the watermark on top of (True) or beneath (False) content.

    Renders the watermark band of the source page and counts distinct colors: a
    single color means the band is blank/uni-color, so the watermark can sit on
    top; anything else means there is content there, so the watermark is placed
    underneath to avoid obscuring it. Mirrors the previous behavior.
    """
    try:
        doc = pdf_oxide.PdfDocument(str(in_pdf))
        with _quiet_pdf_oxide_logs():
            image = _render_page_rgb(doc, 0, 72)
        band_image = image.crop(_band_pixels(doc, band, image.size))
        colors = band_image.getcolors(maxcolors=1 << 24)
        color_count = len(colors) if colors is not None else 2
        logger.debug("Color count in watermark area: %s", color_count)
        return color_count <= 1
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:
        # `pdf_oxide` (via tiny-skia) occasionally panics rendering malformed
        # pages; pyo3 surfaces that as pyo3_runtime.PanicException, which
        # subclasses BaseException rather than Exception, so a plain
        # `except Exception` here would miss it and the panic would crash
        # the whole request. Treat it like any other analysis failure and
        # default to overlaying on top (the common case for the usually-blank
        # left margin).
        logger.warning("Could not analyze watermark area, defaulting to overlay: %s", exc)
        return True


def add_watermark_text_to_pdf(
    watermark: Watermark,
    in_pdf: pathlib.Path | str,
    out_pdf: str | io.FileIO,
    font: str | None = None,
    fsize: int | None = None,
    fcolor: str | None = None,
) -> None:
    """combines/overlays the watermark PDF with the source PDF."""
    font_file: str | None = None
    # None means "use the default"; the defaults live here, in one place.
    if fsize is None:
        fsize = 20
    if fcolor is None:
        fcolor = "#808080"

    if font:
        # if the font parameter is specified, it needs to be either a full path to a otf/tff font file,
        # or just a Font.otf that is then looked up with kpsewhich
        if font[0] == "/":
            font_file = font
        else:
            font_file = subprocess.run(["kpsewhich", font], capture_output=True, text=True, check=False).stdout.rstrip()
        if not font_file or not Path(font_file).exists():
            raise WatermarkError(f"Font not found {font}")

    if watermark.text is None:
        # nothing to do, just return
        return

    rgb = hex_to_rgbf(fcolor)

    try:
        logger.debug("Trying to open PDF file: %s", in_pdf)
        with pikepdf.open(in_pdf) as source:
            logger.debug("pikepdf open file succeeded")
            # do not stamp PDFs that look like PDF/A files
            # see https://github.com/pymupdf/PyMuPDF/discussions/2169#discussioncomment-4657130
            output_intents = source.Root.get("/OutputIntents")
            if isinstance(output_intents, pikepdf.Array) and len(output_intents) > 0:
                logger.warning("Passed PDF file looks like PDF/A, not stamping: %s", in_pdf)
                return

            page = source.pages[0]
            media_box = page.MediaBox
            page_height = float(media_box[3]) - float(media_box[1])

            # Build the watermark text as its own little PDF page and find the
            # true glyph extent (x0,y0,x1,y1) within that page.
            overlay_pdf, (ix0, iy0, ix1, iy1) = _build_watermark_overlay(watermark.text, float(fsize), rgb, font_file)

            # Rotate the overlay 90° counter-clockwise: cm [0 1 -1 0 tx ty] maps
            # overlay point (x,y) -> (tx - y, ty + x). Choose tx/ty so the glyph
            # box lands in the left margin, centered vertically and reading bottom
            # to top. Resulting band on the page (PDF points):
            tx = _BAND_RIGHT + iy0
            ty = page_height / 2.0 - (ix0 + ix1) / 2.0
            band_left = _BAND_RIGHT - (iy1 - iy0)
            band_bottom = ty + ix0
            band_top = ty + ix1
            band = (band_left, band_bottom, _BAND_RIGHT, band_top)

            # Decide placement order based on what is already in the band -- unless
            # page 1 carries an image too large to render safely.
            pixels = _largest_image_pixels(pikepdf.Page(page))
            if pixels > _RENDER_MAX_IMAGE_PIXELS:
                logger.warning("Page 1 has a %d-pixel image, not rendering it; overlaying: %s", pixels, in_pdf)
                put_on_top = True
            else:
                put_on_top = _watermark_should_overlay(in_pdf, band)
            logger.debug("Detected put_on_top: %s", put_on_top)

            # Import the watermark page as a Form XObject and place it.
            with pikepdf.open(io.BytesIO(overlay_pdf)) as overlay_doc:
                xobject = pikepdf.Page(overlay_doc.pages[0]).as_form_xobject()
                xref = source.copy_foreign(xobject)
            page_obj = pikepdf.Page(page)
            # Use a fixed resource name rather than letting pikepdf invent a random
            # one: a random name makes the stamped PDF differ on every run for
            # otherwise identical input, which breaks reproducible builds and the
            # byte-exact comparisons in the test suites.
            name = page_obj.add_resource(xref, pikepdf.Name.XObject, name=pikepdf.Name("/ArXivWatermark"))
            # Wrap the existing content in q/Q so the page's base CTM (some PDFs
            # set a scale/flip transform that is never balanced) cannot leak into
            # our appended content stream and distort the watermark.
            page_obj.contents_add(b"q\n", prepend=True)
            page_obj.contents_add(b"\nQ\n", prepend=False)
            snippet = f"q 0 1 -1 0 {tx:.4f} {ty:.4f} cm {name} Do Q".encode()
            # prepend => underlay (beneath content); append => overlay (on top)
            page_obj.contents_add(snippet, prepend=not put_on_top)

            if watermark.link:
                annotation = pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot,
                    Subtype=pikepdf.Name.Link,
                    Rect=[band_left, band_bottom, _BAND_RIGHT, band_top],
                    Border=[0, 0, 0],
                    A=pikepdf.Dictionary(
                        Type=pikepdf.Name.Action,
                        S=pikepdf.Name.URI,
                        URI=pikepdf.String(watermark.link),
                    ),
                )
                indirect = source.make_indirect(annotation)
                if "/Annots" in page:
                    page.Annots.append(indirect)
                else:
                    page.Annots = pikepdf.Array([indirect])

            if isinstance(out_pdf, io.FileIO):
                logger.debug("Saving to FileIO object")
                source.save(out_pdf, compress_streams=True)
            else:
                logger.debug("Saving watermarked PDF to %s", out_pdf)
                source.save(str(out_pdf), compress_streams=True)
    except pikepdf.PdfError as exc:
        logger.error("Failed to open PDF file: %s - %s", in_pdf, exc, exc_info=True)
        raise WatermarkFileTypeError()
    except WatermarkError:
        raise
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:
        # Same pyo3_runtime.PanicException concern as in _watermark_should_overlay:
        # a Rust panic from pdf_oxide subclasses BaseException, not Exception,
        # so this must not be narrowed back to `except Exception`.
        logger.error("Failed to watermark PDF file: %s - %s", in_pdf, exc, exc_info=True)
        raise WatermarkError()


def add_watermark_text_to_pdf_bounded(
    watermark: Watermark,
    in_pdf: pathlib.Path | str,
    out_pdf: str,
    font: str | None = None,
    fsize: int | None = None,
    fcolor: str | None = None,
    timeout: float = DEFAULT_WATERMARK_TIMEOUT,
) -> None:
    """Run add_watermark_text_to_pdf(), bounded by a hard wall-clock timeout.

    pdf_oxide is a Rust extension (via pyo3); if it hangs on pathological input
    it may never hand control back to Python, so neither a thread-based timeout
    nor SIGALRM is guaranteed to interrupt it. A separate OS process is the
    only mechanism that can be reliably killed regardless of what the hang
    looks like, so this runs the real call out-of-process via
    _watermark_worker_main and SIGKILLs it on timeout - the same
    Popen-plus-communicate(timeout=)-plus-kill() pattern already used for
    every pdflatex/bibtex subprocess in this service.

    A plain subprocess, not multiprocessing.Process: the hypercorn worker
    that ends up calling this is itself a daemonic multiprocessing.Process,
    and Python refuses to let a daemonic process start multiprocessing
    children ("daemonic processes are not allowed to have children") -
    subprocess.Popen has no such restriction.
    """
    # -I: neither the cwd nor PYTHONPATH goes on sys.path, so a module planted
    # there cannot stand in for the worker (2026-12-20 RCE: the cwd is the
    # service user's writable home)
    args = [
        sys.executable,
        "-I",
        "-m",
        "arxiv_pdf_watermark._watermark_worker_main",
        str(in_pdf),
        str(out_pdf),
        watermark.text or "",
        watermark.link or "",
        font or "",
        str(fsize) if fsize is not None else "",
        fcolor or "",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        _out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.error("Watermarking timed out after %.1fs, killing worker pid %s", timeout, proc.pid)
        proc.kill()
        proc.communicate()
        raise WatermarkTimeout(f"Watermarking did not finish within {timeout:.0f}s") from None

    if proc.returncode == 0:
        return
    err = err.strip() or f"watermark worker exited with code {proc.returncode}"
    if err.startswith("WatermarkFileTypeError"):
        raise WatermarkFileTypeError(err)
    raise WatermarkError(err)
