"""Symlinks and FIFOs from an uploaded archive are removed after unpacking.

tar refuses to write through a symlink from the archive but still creates it, and
the service follows links outside the sandbox (chmod_775 changed the mode of the
target, the TeX log was read through it).
"""

import io
import os
import tarfile
import tempfile
import unittest

from tex2pdf.tarball import unpack_tarball


def _member(name: str, kind: bytes, linkname: str = "", data: bytes = b"") -> tuple[tarfile.TarInfo, io.BytesIO | None]:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = linkname
    info.size = len(data)
    info.mode = 0o755 if kind == tarfile.DIRTYPE else 0o644
    return info, io.BytesIO(data) if kind == tarfile.REGTYPE else None


class TestUnpackDropsLinks(unittest.TestCase):
    def test_only_regular_files_and_directories_remain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_dir = os.path.join(tmp, "in")
            os.mkdir(in_dir)
            archive = os.path.join(tmp, "src.tar.gz")
            with tarfile.open(archive, "w:gz") as tar:
                for info, data in (
                    _member("main.tex", tarfile.REGTYPE, data=b"\\\\documentclass{article}\\n"),
                    _member("main.log", tarfile.SYMTYPE, linkname="/etc/hostname"),
                    _member("root", tarfile.SYMTYPE, linkname="/"),
                    _member("sub", tarfile.DIRTYPE),
                    _member("sub/again.tex", tarfile.SYMTYPE, linkname="../main.tex"),
                    _member("pipe", tarfile.FIFOTYPE),
                ):
                    tar.addfile(info, data)
            unpack_tarball(in_dir, archive, {})
            left = sorted(os.path.relpath(os.path.join(d, n), in_dir) for d, ds, fs in os.walk(in_dir) for n in ds + fs)
            self.assertEqual(left, ["main.tex", "sub"])


if __name__ == "__main__":
    unittest.main()
