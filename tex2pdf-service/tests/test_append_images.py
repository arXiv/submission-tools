"""AutoTeX's cached gif/png/jpeg become centered pages at the end of the PDF, in CIT's order."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pikepdf
from PIL import Image
from tex2pdf import converter_driver
from tex2pdf.doc_converter import append_centered_images, cit_figure_order


def one_page_pdf(path: Path) -> None:
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(612, 792))
        pdf.save(path)


def placement(page: pikepdf.Page) -> tuple[float, ...]:
    m = re.search(rb"q (\S+) 0 0 (\S+) (\S+) (\S+) cm /Im0 Do Q", page.Contents.read_bytes())
    assert m
    return tuple(float(v) for v in m.groups())


class AppendImagesTest(unittest.TestCase):
    def test_cit_order(self) -> None:
        names = ["0612024v1.fig10a.gif", "0612024v1.fig2a.gif", "0612024v1.fig1b.gif", "0612024v1.fig1a.gif"]
        self.assertEqual(
            [os.path.basename(p) for p in cit_figure_order([f"/c/{n}" for n in names])],
            ["0612024v1.fig1a.gif", "0612024v1.fig1b.gif", "0612024v1.fig2a.gif", "0612024v1.fig10a.gif"],
        )
        # the paper id's version is not the number of a name without one (that sorts by name, as on CIT)
        self.assertEqual(
            cit_figure_order(["1407.5155v3.zz.png", "1407.5155v3.fig2.png", "1407.5155v3.a.png"]),
            ["1407.5155v3.a.png", "1407.5155v3.fig2.png", "1407.5155v3.zz.png"],
        )

    def test_centered_and_shrunk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp, "p.pdf")
            one_page_pdf(pdf)
            Image.new("RGBA", (200, 100), (255, 0, 0, 128)).save(Path(tmp, "small.png"))
            Image.new("P", (1000, 500)).save(Path(tmp, "big.gif"))
            Image.new("L", (600, 300)).save(Path(tmp, "hires.jpg"), dpi=(300, 300))
            Path(tmp, "broken.gif").write_bytes(b"not a gif")
            paths = [str(Path(tmp, n)) for n in ("small.png", "big.gif", "broken.gif", "hires.jpg")]
            appended, skipped = append_centered_images(str(pdf), paths)
            self.assertEqual(appended, [paths[0], paths[1], paths[3]])
            self.assertEqual(list(skipped), [paths[2]])
            with pikepdf.open(pdf) as doc:
                self.assertEqual(len(doc.pages), 4)
                for page in doc.pages[1:]:
                    self.assertEqual([float(page.mediabox[i]) for i in range(4)], [0, 0, 612, 792])
                    w, h, x, y = placement(page)
                    self.assertAlmostEqual(x + w / 2, 306, places=2)
                    self.assertAlmostEqual(y + h / 2, 396, places=2)
                self.assertEqual(placement(doc.pages[1])[:2], (200, 100))  # 72 dpi without dpi info
                self.assertAlmostEqual(placement(doc.pages[2])[0], 612 - 144, places=2)  # shrunk into 1 in margins
                self.assertEqual(placement(doc.pages[3])[:2], (144, 72))  # 600 x 300 px at 300 dpi
                self.assertEqual(doc.pages[1].Resources.XObject.Im0.ColorSpace, pikepdf.Name.DeviceRGB)
                self.assertEqual(doc.pages[3].Resources.XObject.Im0.ColorSpace, pikepdf.Name.DeviceGray)

    def test_autotex_driver_appends_cached_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            driver = converter_driver.AutoTeXConverterDriver(tmp, "src.tar.gz", tag="cs/0703087v1")
            cache = Path(driver.in_dir, "tex_cache", "cs")
            Path(driver.out_dir).mkdir(parents=True, exist_ok=True)

            def autotex(*_args: object, **_kwargs: object) -> tuple[str, str]:
                cache.mkdir(parents=True)
                one_page_pdf(cache / "0703087v1.pdf")
                for name in ("fig10.png", "fig2.png", "fig3.gif"):
                    Image.new("RGB", (100, 100)).save(cache / f"0703087v1.{name}")
                # a truncated upload (as nucl-th/9901072v1's gifs): skipped and reported in the outcome
                cut = cache / "0703087v1.fig3.gif"
                cut.write_bytes(cut.read_bytes()[:-20])
                return "", ""

            with mock.patch.object(converter_driver.subprocess, "Popen") as popen:
                child = popen.return_value.__enter__.return_value
                child.communicate.side_effect = autotex
                child.returncode = 0
                self.assertEqual(driver.generate_pdf(), "0703087v1.pdf")
            self.assertEqual(driver.outcome["appended_figures"], ["0703087v1.fig2.png", "0703087v1.fig10.png"])
            self.assertEqual(list(driver.outcome["skipped_figures"]), ["0703087v1.fig3.gif"])
            self.assertIn("truncated", driver.outcome["skipped_figures"]["0703087v1.fig3.gif"])
            with pikepdf.open(Path(driver.out_dir, "0703087v1.pdf")) as doc:
                self.assertEqual(len(doc.pages), 3)


if __name__ == "__main__":
    unittest.main()
