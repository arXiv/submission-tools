"""Handle submission tarballs.

Sets up the tempdir for unpacking the archive file, and unpacks the archive.

"""

import os
import shlex
import stat
import subprocess

from fastapi import UploadFile

from .service_logger import get_logger


class UnsupportedArchive(Exception):
    """Submitted archive file extension is not recognized."""

    pass


class RemovedSubmission(Exception):
    """Submitted archive contains the removed.txt and cannot proceed."""

    pass


class ZZRMUnderspecified(Exception):
    """Submitted archive either misses a 00README file or it is underspecified."""

    pass


class ZZRMUnsupportedCompiler(Exception):
    """Submitted archive contains 00Readme but compiler is not supported."""

    pass


def chmod_775(root_dir: str) -> None:
    """Recursively chmod 775 the directory."""
    for dirpath, _dirnames, filenames in os.walk(root_dir):
        os.chmod(dirpath, 0o0775)
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            current_permissions = stat.S_IMODE(os.lstat(filepath).st_mode)

            # Set the permissions to 0o0775
            new_permissions = current_permissions | 0o0775
            os.chmod(filepath, new_permissions)
            pass
        pass
    pass


def prep_tempdir(tempdir: str) -> tuple[str, str]:
    """Prepare the tempdir for unpacking the archive file."""
    in_dir = os.path.join(tempdir, "in")
    out_dir = os.path.join(tempdir, "out")
    os.mkdir(in_dir, mode=0o0775)
    os.mkdir(out_dir, mode=0o0775)
    # chmod_775(tempdir)
    return in_dir, out_dir


def safe_upload_filename(filename: str | None, default: str = "download") -> str:
    """Collapse the client-supplied upload filename to a bare basename.

    The multipart filename is chosen by the caller. An absolute name makes
    os.path.join() drop the directory, and "../" walks out of it, so the
    upload (and, for /stamp/, the stamped output) would be written wherever
    the service user can write: an upload named
    .../site-packages/sitecustomize.py gave code execution in production.
    """
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    if name in {"", ".", ".."} or "\x00" in name:
        return default
    return name


async def save_stream(in_dir: str, incoming: UploadFile, filename: str, _log_extra: dict) -> None:
    """Save the incoming stream to a file. Used for receiving the submission archive file.

    filename must be a bare name (see safe_upload_filename): anything that
    would land outside in_dir is refused.
    """
    local_file = os.path.join(in_dir, filename)
    if os.path.dirname(os.path.abspath(local_file)) != os.path.abspath(in_dir):
        raise ValueError(f"upload filename {filename!r} leaves the upload directory")
    with open(local_file, "wb") as fd:
        while chunk := await incoming.read(8192):  # Read and write in chunks
            fd.write(chunk)
        pass
    pass


def drop_special_files(root_dir: str, log_extra: dict) -> None:
    """Remove everything but regular files and directories from an unpacked archive.

    tar refuses to write through a symlink from the archive, but it still creates the
    link, and this service follows links outside the sandbox (chmod_775, reading the
    TeX log); a FIFO blocks its reader. arXiv's submission system removes symlinks
    on upload too (arXiv::Submit::Upload::clean_files).
    """
    os.chmod(root_dir, 0o0775)
    for dirpath, dirnames, filenames in os.walk(root_dir):
        for name in [*dirnames, *filenames]:
            path = os.path.join(dirpath, name)
            if os.path.islink(path) or not (os.path.isfile(path) or os.path.isdir(path)):
                get_logger().warning(
                    "Removed %s from the archive: not a regular file", os.path.relpath(path, root_dir), extra=log_extra
                )
                os.unlink(path)
                if name in dirnames:
                    dirnames.remove(name)
            elif os.path.isdir(path):
                # the archive sets the directory modes: normalize before the walk enters it
                os.chmod(path, 0o0775)


def unpack_tarball(in_dir: str, filename: str, log_extra: dict) -> None:
    """Unpack the submission archive file."""
    if filename.endswith(".tar.gz"):
        args = ["tar", "xzf", filename]
    elif filename.endswith(".tar"):
        args = ["tar", "xf", filename]
    elif filename.endswith(".zip"):
        args = ["unzip", filename, "-d", in_dir]
    else:
        raise UnsupportedArchive(f"Unknown file type: {os.path.basename(filename)}")
    logger = get_logger()
    logger.debug(f"Unpacking: {shlex.join(args)}", extra=log_extra)
    subprocess.call(args, cwd=in_dir)
    drop_special_files(in_dir, log_extra)
    logger.debug(f"in_dir: {in_dir}: " + repr(os.listdir(in_dir)), extra=log_extra)
    # os.unlink(filename)
    if "removed.txt" in os.listdir(in_dir):
        raise RemovedSubmission("This archive cannot be processed.")
    pass
