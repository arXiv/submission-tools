"""The client-supplied upload filename must not decide where files are written.

An upload named with an absolute path (or ../) was written outside the
request's temp directory by /stamp/, /convert/ and /autotex/; in production
an upload named .../site-packages/sitecustomize.py gave code execution.
"""

import asyncio
import io
import os
import tempfile
import unittest

from fastapi import BackgroundTasks, UploadFile
from tex2pdf.tarball import safe_upload_filename, save_stream
from tex2pdf.tex2pdf_api import stamp_pdf


class TestSafeUploadFilename(unittest.TestCase):
    def test_collapses_to_basename(self) -> None:
        self.assertEqual(safe_upload_filename("/home/worker/.venv/sitecustomize.py"), "sitecustomize.py")
        self.assertEqual(safe_upload_filename("../../etc/x.pdf"), "x.pdf")
        self.assertEqual(safe_upload_filename("..\\..\\x.pdf"), "x.pdf")
        self.assertEqual(safe_upload_filename("2612.21289.tar.gz"), "2612.21289.tar.gz")

    def test_unusable_names_get_the_default(self) -> None:
        for name in (None, "", ".", "..", "/", "dir/", "a\x00b"):
            self.assertEqual(safe_upload_filename(name), "download", name)


class TestSaveStream(unittest.TestCase):
    def test_refuses_names_that_leave_the_directory(self) -> None:
        with tempfile.TemporaryDirectory() as top:
            in_dir = os.path.join(top, "in")
            os.mkdir(in_dir)
            for name in (os.path.join(top, "outside"), "../outside", "sub/x"):
                upload = UploadFile(io.BytesIO(b"x"), filename=name)
                with self.assertRaises(ValueError, msg=name):
                    asyncio.run(save_stream(in_dir, upload, name, {}))
            self.assertFalse(os.path.exists(os.path.join(top, "outside")))


class TestStampEndpoint(unittest.TestCase):
    def test_absolute_upload_name_is_not_written_there(self) -> None:
        with tempfile.TemporaryDirectory() as top:
            target = os.path.join(top, "sitecustomize.py")
            upload = UploadFile(io.BytesIO(b"print('owned')\n"), filename=target)
            response = asyncio.run(stamp_pdf(BackgroundTasks(), upload, watermark_text="arXiv:2612.00001v1"))
            # not a PDF, so the stamp fails; what matters is where the upload went
            self.assertEqual(response.status_code, 400)
            self.assertFalse(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
