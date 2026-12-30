"""Build the Thunderbird extension without truncating an existing XPI."""
import argparse
import os
import stat
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
EXTENSION_FILES = ("background.js", "bridge-security.js", "manifest.json", "options.html", "options.js")


def package(source, destination):
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if destination.suffix.lower() != ".xpi":
        raise ValueError("The output must have an .xpi extension.")
    if ((destination.parent.resolve() / destination.name).is_relative_to(source) or
            destination.resolve().is_relative_to(source)):
        raise ValueError("The output must be outside the Thunderbird source directory.")
    # Build beside the destination first. Some Windows filesystems cannot
    # truncate or replace an XPI while Thunderbird has it open.
    try:
        fd, name = tempfile.mkstemp(prefix="private-ai-bridge-", suffix=".xpi", dir=destination.parent)
    except OSError:
        tempdir = Path(tempfile.gettempdir()).resolve()
        if tempdir.is_relative_to(source):
            raise OSError("The system temporary directory is inside the extension source directory.")
        fd, name = tempfile.mkstemp(prefix="private-ai-bridge-", suffix=".xpi", dir=tempdir)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w+b") as stream:
            with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
                for name in EXTENSION_FILES:
                    path = source / name
                    info = path.lstat()
                    if (not stat.S_ISREG(info.st_mode) or
                            getattr(info, "st_file_attributes", 0) & 0x400):
                        raise ValueError(f"Extension source must be a regular file: {name}")
                    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                    with os.fdopen(os.open(path, flags), "rb") as source_file:
                        opened = os.fstat(source_file.fileno())
                        if not os.path.samestat(info, opened) or not stat.S_ISREG(opened.st_mode):
                            raise ValueError(f"Extension source changed while opening: {name}")
                        archive.writestr(name, source_file.read())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    try:
        os.replace(temporary, destination)
        return destination, None
    except OSError as exc:
        # The completed archive remains usable even if the original is locked
        # or the destination filesystem does not support replacement.
        return temporary, exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "private-ai-bridge.xpi",
                        help="Preferred output path")
    args = parser.parse_args(argv)
    try:
        path, warning = package(ROOT / "thunderbird", args.output)
    except (OSError, ValueError) as exc:
        print(f"Could not build the extension: {exc}", file=sys.stderr)
        return 1
    if warning:
        print(f"Could not replace the preferred output ({warning}). Using a new XPI instead.", file=sys.stderr)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
