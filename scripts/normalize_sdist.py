"""Rewrite an sdist so the same contents always give the same bytes.

The build backend stamps entries with the build time and the builder's user; this rewrites the archive
with sorted entries, one fixed mtime, root ownership with no names, normalized modes and a gzip header
with no timestamp and no file name. File contents are untouched.

Usage: normalize_sdist.py <sdist.tar.gz> [epoch]
"""

from __future__ import annotations

import gzip
import io
import sys
import tarfile
from pathlib import Path


def normalize(path: Path, epoch: int = 0) -> None:
    """Rewrite ``path`` in place deterministically."""
    with tarfile.open(path, "r:gz") as source:
        members = sorted(source.getmembers(), key=lambda member: member.name)
        payload = {
            member.name: source.extractfile(member).read()  # type: ignore[union-attr]
            for member in members
            if member.isfile()
        }
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as target:
        for member in members:
            entry = tarfile.TarInfo(member.name)
            entry.mtime, entry.uid, entry.gid, entry.uname, entry.gname = (
                epoch,
                0,
                0,
                "",
                "",
            )
            if member.isdir():
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                target.addfile(entry)
            elif member.isfile():
                entry.size = len(payload[member.name])
                entry.mode = 0o755 if member.mode & 0o100 else 0o644
                target.addfile(entry, io.BytesIO(payload[member.name]))
            else:
                raise ValueError(
                    f"sdist member {member.name} is neither a file nor a directory"
                )
    with (
        path.open("wb") as out,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9
        ) as gz,
    ):
        gz.write(raw.getvalue())


if __name__ == "__main__":
    normalize(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 0)
