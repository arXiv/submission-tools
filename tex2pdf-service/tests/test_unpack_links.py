"""Symlinks and FIFOs from an uploaded archive are removed after unpacking.

tar refuses to write through a symlink from the archive but still creates it, and
the service follows links outside the sandbox (chmod_775 changed the mode of the
target, the TeX log was read through it).
"""

import io
import os
import stat
import tarfile
import tempfile
import unittest

from tex2pdf.tarball import unpack_tarball


def _member(
    name: str, kind: bytes, linkname: str = "", data: bytes = b"", mode: int | None = None
) -> tuple[tarfile.TarInfo, io.BytesIO | None]:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = linkname
    info.size = len(data)
    info.mode = mode if mode is not None else 0o755 if kind == tarfile.DIRTYPE else 0o644
    return info, io.BytesIO(data) if kind == tarfile.REGTYPE else None


def _unpack(members: list[tuple[tarfile.TarInfo, io.BytesIO | None]]) -> dict[str, int]:
    """Unpack an archive of the members; return what is left, path -> mode."""
    with tempfile.TemporaryDirectory() as tmp:
        in_dir = os.path.join(tmp, "in")
        os.mkdir(in_dir)
        archive = os.path.join(tmp, "src.tar.gz")
        with tarfile.open(archive, "w:gz") as tar:
            for info, data in members:
                tar.addfile(info, data)
        unpack_tarball(in_dir, archive, {})
        left = {".": stat.S_IMODE(os.lstat(in_dir).st_mode)}
        for d, ds, fs in os.walk(in_dir):
            for n in ds + fs:
                path = os.path.join(d, n)
                left[os.path.relpath(path, in_dir)] = stat.S_IMODE(os.lstat(path).st_mode)
        return left


class TestUnpackDropsLinks(unittest.TestCase):
    def test_only_regular_files_and_directories_remain(self) -> None:
        left = _unpack(
            [
                _member("main.tex", tarfile.REGTYPE, data=b"\\\\documentclass{article}\\n"),
                _member("main.log", tarfile.SYMTYPE, linkname="/etc/hostname"),
                _member("root", tarfile.SYMTYPE, linkname="/"),
                _member("sub", tarfile.DIRTYPE),
                _member("sub/again.tex", tarfile.SYMTYPE, linkname="../main.tex"),
                _member("pipe", tarfile.FIFOTYPE),
            ]
        )
        self.assertEqual(sorted(left), [".", "main.tex", "sub"])

    def test_restrictive_directory_modes(self) -> None:
        # the archive sets the directory modes, the unpack directory's own ("."
        # entry) included: links must still be removed, not fail the request
        left = _unpack(
            [
                _member(".", tarfile.DIRTYPE, mode=0o555),
                _member("main.tex", tarfile.REGTYPE, data=b"\\\\documentclass{article}\\n"),
                _member("main.log", tarfile.SYMTYPE, linkname="/etc/hostname"),
                _member("ro", tarfile.DIRTYPE, mode=0o555),
                _member("ro/keep.tex", tarfile.REGTYPE, data=b"%\\n"),
                _member("ro/link.tex", tarfile.SYMTYPE, linkname="/etc/hostname"),
                _member("locked", tarfile.DIRTYPE, mode=0o000),
                _member("locked/inner", tarfile.DIRTYPE, mode=0o555),
                _member("locked/inner/keep.tex", tarfile.REGTYPE, data=b"%\\n"),
                _member("locked/inner/link.tex", tarfile.SYMTYPE, linkname="../../main.tex"),
            ]
        )
        self.assertEqual(
            sorted(left), [".", "locked", "locked/inner", "locked/inner/keep.tex", "main.tex", "ro", "ro/keep.tex"]
        )
        for path in (".", "locked", "locked/inner", "ro"):
            self.assertEqual(left[path], 0o775, path)


if __name__ == "__main__":
    unittest.main()
