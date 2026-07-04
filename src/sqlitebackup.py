"""Copy a live SQLite database through the backup API and verify the copy."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Sequence

DEFAULT_KEEP = 5
DEFAULT_PREFIX = "backup"
MANIFEST_NAME = "manifest.json"
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"


class BackupError(RuntimeError):
    """Raised when a copy cannot be created or fails verification."""


@dataclass(frozen=True)
class BackupRecord:
    """Result of a single backup run."""

    path: Path
    created_at: str
    bytes: int
    pages: int
    integrity: str

    def as_dict(self) -> dict:
        return {
            "path": self.path.name,
            "created_at": self.created_at,
            "bytes": self.bytes,
            "pages": self.pages,
            "integrity": self.integrity,
        }


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="sqlitebackup",
        description="Copy a live SQLite database and verify the copy.",
    )
    parser.add_argument("database", type=Path, help="source database file")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("backups"),
        help="directory that receives the copies (default: backups)",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP,
        help="number of copies to retain (default: 5)",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_PREFIX,
        help="filename prefix for copies (default: backup)",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=-1,
        help="pages per backup step, -1 copies everything at once",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="suppress the summary line on stdout",
    )
    return parser.parse_args(argv)


def open_source(path: Path) -> sqlite3.Connection:
    """Open the source database read-only so writers are never blocked."""
    if not path.is_file():
        raise BackupError(f"database not found: {path}")
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5.0)


def open_target(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path, timeout=5.0)


def copy_database(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    pages: int = -1,
) -> int:
    """Stream pages from source to target and return the number of steps done."""
    return source.backup(target, pages=pages)


def check_integrity(connection: sqlite3.Connection) -> str:
    row = connection.execute("PRAGMA integrity_check").fetchone()
    return str(row[0]) if row else "unknown"


def count_pages(connection: sqlite3.Connection) -> int:
    row = connection.execute("PRAGMA page_count").fetchone()
    return int(row[0]) if row else 0


def create_backup(
    source_path: Path,
    out_dir: Path,
    prefix: str = DEFAULT_PREFIX,
    pages: int = -1,
    now: Optional[datetime] = None,
) -> BackupRecord:
    """Copy the source database, verify the copy, and return its record."""
    stamp = (now or datetime.now(timezone.utc)).strftime(STAMP_FORMAT)
    out_dir.mkdir(parents=True, exist_ok=True)
    target_path = out_dir / f"{prefix}-{stamp}.db"

    source = open_source(source_path)
    try:
        target = open_target(target_path)
        try:
            copy_database(source, target, pages=pages)
            target.commit()
            integrity = check_integrity(target)
            total_pages = count_pages(target)
        finally:
            target.close()
    finally:
        source.close()

    if integrity != "ok":
        target_path.unlink(missing_ok=True)
        raise BackupError(f"integrity check failed: {integrity}")

    return BackupRecord(
        path=target_path,
        created_at=stamp,
        bytes=target_path.stat().st_size,
        pages=total_pages,
        integrity=integrity,
    )


def list_backups(out_dir: Path, prefix: str = DEFAULT_PREFIX) -> List[Path]:
    """Return existing copies for this prefix, oldest first."""
    if not out_dir.is_dir():
        return []
    return sorted(out_dir.glob(f"{prefix}-*.db"))


def prune_backups(
    out_dir: Path,
    keep: int,
    prefix: str = DEFAULT_PREFIX,
) -> List[Path]:
    """Delete the oldest copies so at most ``keep`` remain."""
    if keep < 1:
        raise BackupError("--keep must be at least 1")
    backups = list_backups(out_dir, prefix)
    excess = backups[: max(0, len(backups) - keep)]
    for path in excess:
        path.unlink(missing_ok=True)
    return excess


def build_manifest(out_dir: Path, prefix: str = DEFAULT_PREFIX) -> dict:
    entries = [
        {"path": path.name, "bytes": path.stat().st_size}
        for path in list_backups(out_dir, prefix)
    ]
    return {
        "generated_at": datetime.now(timezone.utc).strftime(STAMP_FORMAT),
        "prefix": prefix,
        "count": len(entries),
        "backups": entries,
    }


def write_manifest(out_dir: Path, prefix: str = DEFAULT_PREFIX) -> Path:
    path = out_dir / MANIFEST_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(build_manifest(out_dir, prefix), indent=2)
    path.write_text(payload + "\n", encoding="utf-8")
    return path


def run(args: argparse.Namespace) -> int:
    if args.keep < 1:
        raise BackupError("--keep must be at least 1")
    record = create_backup(
        args.database,
        args.out,
        prefix=args.prefix,
        pages=args.pages,
    )
    removed = prune_backups(args.out, args.keep, prefix=args.prefix)
    write_manifest(args.out, args.prefix)
    if not args.quiet:
        print(
            f"backup {record.path} "
            f"({record.bytes} bytes, integrity {record.integrity})"
        )
        print(f"pruned {len(removed)} old backup(s)")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except (BackupError, sqlite3.Error) as exc:
        print(f"sqlitebackup: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
