"""Turn multiple documents into one PDF."""

import os
import re
import shlex
import shutil
import subprocess
import zlib
from functools import cmp_to_key

import pikepdf
from PIL import Image, UnidentifiedImageError

from . import graphics_exts
from .service_logger import get_logger


def convert_image_to_pdf(image_path: str, pdf_path: str) -> str:
    """Convert an image to a PDF."""
    image: Image.Image = Image.open(image_path)
    try:
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.save(pdf_path, "PDF", resolution=100.0)
    finally:
        image.close()
        pass
    return pdf_path


def by_num_then_name(a: str, b: str) -> int:
    """CIT's src2ps/CombinedPS order: fig1, fig2, fig2a, fig10 (last number before the suffix, then name)."""
    na, nb = re.search(r"\D(\d+)\D+$", a), re.search(r"\D(\d+)\D+$", b)
    if na and nb and int(na[1]) != int(nb[1]):
        return int(na[1]) - int(nb[1])
    return (a > b) - (a < b)


def cit_figure_order(paths: list[str]) -> list[str]:
    """Sort cached figures <id>vN.<name> by <name> in CIT's order."""

    def name(path: str) -> str:
        return re.sub(r"^.*?v\d+\.", "", os.path.basename(path))

    def cmp(a: str, b: str) -> int:
        return by_num_then_name(name(a), name(b))

    return sorted(paths, key=cmp_to_key(cmp))


def append_centered_images(pdf_path: str, images: list[str], margin: float = 72.0) -> tuple[list[str], dict[str, str]]:
    """Append each image as a page of the PDF's first-page size, centered.

    An image keeps its own size (its dpi, 72 if it has none) and is only shrunk, to fit inside margin.
    An image Pillow cannot read completely (unknown format, truncated or corrupt data) is skipped.
    Returns the images appended and the images skipped, with the reason.
    """
    logger = get_logger()
    appended = []
    skipped: dict[str, str] = {}
    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        box = pdf.pages[0].mediabox
        x0, y0, x1, y1 = (float(box[i]) for i in range(4))
        for path in images:
            try:
                with Image.open(path) as img:
                    dpi = float(img.info.get("dpi", (72, 72))[0]) or 72.0
                    if img.mode in ("1", "L"):
                        pixels = img.convert("L")
                    else:  # ponytail: transparency goes onto white, an animated GIF gives its first frame
                        rgba = img.convert("RGBA")
                        pixels = Image.new("RGB", rgba.size, "white")
                        pixels.paste(rgba, mask=rgba.getchannel("A"))
            except (UnidentifiedImageError, OSError) as exc:
                logger.warning("Cannot append image %s: %s", path, exc)
                skipped[path] = str(exc)
                continue
            w, h = pixels.size
            scale = 72.0 / dpi
            scale *= min(1.0, (x1 - x0 - 2 * margin) / (w * scale), (y1 - y0 - 2 * margin) / (h * scale))
            dw, dh = w * scale, h * scale
            image = pikepdf.Stream(
                pdf,
                zlib.compress(pixels.tobytes()),
                Type=pikepdf.Name.XObject,
                Subtype=pikepdf.Name.Image,
                Width=w,
                Height=h,
                ColorSpace=pikepdf.Name.DeviceGray if pixels.mode == "L" else pikepdf.Name.DeviceRGB,
                BitsPerComponent=8,
                Filter=pikepdf.Name.FlateDecode,
            )
            x, y = x0 + (x1 - x0 - dw) / 2, y0 + (y1 - y0 - dh) / 2
            page = pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[x0, y0, x1, y1],
                Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image)),
                Contents=pdf.make_stream(f"q {dw:.3f} 0 0 {dh:.3f} {x:.3f} {y:.3f} cm /Im0 Do Q".encode()),
            )
            pdf.pages.append(pikepdf.Page(pdf.make_indirect(page)))
            appended.append(path)
        if appended:
            pdf.save(pdf_path)
    return appended, skipped


def strip_to_basename(path_list: list[str], extent: None | str = None) -> list[str]:
    """Strip the path to the basename."""
    if extent is None:
        return [os.path.basename(path) for path in path_list]
    return [os.path.splitext(os.path.basename(path))[0] + extent for path in path_list]


def combine_documents(
    doc_list: list[str], out_dir: str, out_filename: str, log_extra: dict | None = None
) -> tuple[str, list, list, dict]:
    """Combine multiple PDFs and maybe some pictures, and images into one PDF.

    Args:
        doc_list (list): List of documents. (can be in any dir)
        out_dir (str): Output directory.
        out_filename (str): Name of output PDF.
        log_extra (dict): Extra logging information.
    """
    output_path = os.path.join(out_dir, out_filename)
    converted_docs: list[str] = []
    failed_docs: list[str] = []
    addon_outcome: dict[str, dict] = {}
    # if we have only one pdf document in the list, return it as is
    if len(doc_list) == 1 and doc_list[0].lower().endswith(".pdf"):
        if doc_list[0] != output_path:
            shutil.move(doc_list[0], output_path)
        converted_docs.append(os.path.basename(doc_list[0]))
        return out_filename, converted_docs, failed_docs, addon_outcome

    logger = get_logger()
    effective_pdf_list = []
    # first collection list of pdfs to be combined (normal and converted images)
    for doc_path in doc_list:
        [stem, ext] = os.path.splitext(doc_path)
        # This should exist but be safe.
        if not os.path.exists(doc_path):
            logger.warning("Document requested to be joined is not available: %s", doc_path, extra=log_extra)
            continue
        if ext.lower() == ".pdf":  # This should not need lower() but be safe. Should I assert?
            effective_pdf_list.append(doc_path)
        elif ext.lower() in graphics_exts:
            temp_pdf = os.path.join(out_dir, stem + ".pdf")
            try:
                pdf_filename = convert_image_to_pdf(doc_path, temp_pdf)
                if pdf_filename and os.path.exists(pdf_filename):
                    effective_pdf_list.append(temp_pdf)
                    converted_docs.append(doc_path)
            except UnidentifiedImageError:
                failed_docs.append(doc_path)
                logger.warning("Unsupported %s", doc_path, extra=log_extra)
            except Exception as _exc:
                failed_docs.append(doc_path)
                logger.warning("Unknown error %s", doc_path, extra=log_extra, exc_info=True)
    if len(effective_pdf_list) == 0:
        # this should not happen, we should have at least one pdf from the tex file
        raise Exception("No documents have been found.")
    if len(effective_pdf_list) == 1:
        # we didn't return above where we check for len(doc_list) == 1
        # so this is an image that has been converted to pdf.
        # Somehow surprising ... do we have such submissions?
        if effective_pdf_list[0] != output_path:
            shutil.move(effective_pdf_list[0], output_path)
        converted_docs.append(os.path.basename(effective_pdf_list[0]))
        return out_filename, strip_to_basename(converted_docs), strip_to_basename(failed_docs), addon_outcome

    # call gs to combine the pdf
    # we cannot use pikepdf (easily) here since it breaks annotations (links)
    combine_programs_priority_list = ["pdfcpu", "gs", "pdftk"]
    combine_programs = {
        "gs": [
            "gs",
            "-sDEVICE=pdfwrite",
            "-dNOPAUSE",
            "-dBATCH",
            "-dSAFER",
            f"-sOutputFile={output_path}",
            *effective_pdf_list,
        ],
        "pdftk": ["pdftk", *effective_pdf_list, "cat", "output", output_path],
        "pdfcpu": ["pdfcpu", "merge", "-offline", output_path, *effective_pdf_list],
    }
    for prog in combine_programs_priority_list:
        cmds = combine_programs[prog]
        logger.debug("Running %s to combine pdfs: %s", prog, shlex.join(cmds), extra=log_extra)
        try:
            ret = subprocess.run(cmds, capture_output=True, timeout=60, check=True, text=True)
        except subprocess.TimeoutExpired as e:
            logger.warning("%s command timed out, trying next: %s", prog, e, extra=log_extra)
            continue
        except subprocess.CalledProcessError as e:
            logger.warning(
                "%s command failed, trying next. returncode: %s, output: %s",
                prog,
                e.returncode,
                e.output,
                extra=log_extra,
            )
            continue
        if not ret:
            raise Exception("Concatenation of PDF files failed with all programs, giving up.")
        addon_outcome["pdfconcat"] = {}
        addon_outcome["pdfconcat"]["prog"] = prog
        addon_outcome["pdfconcat"]["stdout"] = ret.stdout
        addon_outcome["pdfconcat"]["stderr"] = ret.stderr
        addon_outcome["pdfconcat"]["return_code"] = ret.returncode
        break
    return out_filename, strip_to_basename(converted_docs), strip_to_basename(failed_docs), addon_outcome
