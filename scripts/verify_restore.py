"""Verify a completed backup, restore it to isolation and compare core row counts."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(backup: Path, marker: Path, restore_dir: Path) -> dict:
    if not marker.is_file():
        raise ValueError("backup completion marker is missing")
    metadata = json.loads(marker.read_text(encoding="utf-8"))
    if metadata.get("backup_file") != backup.name or not backup.is_file():
        raise ValueError("backup completion marker is missing or mismatched")
    digest = sha256_file(backup)
    if digest != metadata.get("sha256"):
        raise ValueError("backup checksum mismatch")
    restore_dir.mkdir(parents=True, exist_ok=True)
    if restore_dir.stat().st_mode & 0o077:
        raise PermissionError("restore directory must not grant group or other access")
    target = restore_dir / (backup.stem + ".restored.sqlite3")
    shutil.copyfile(backup, target)
    target.chmod(0o600)
    with sqlite3.connect(target) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            target.unlink(missing_ok=True)
            raise ValueError("restored database integrity check failed")
        counts = {table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
                  for table in metadata["record_counts"]}
        if counts != metadata["record_counts"]:
            target.unlink(missing_ok=True)
            raise ValueError("restored table counts do not match backup metadata")
        has_version = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        version = db.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone() if has_version else None
        version = version[0] if version else None
        if version != metadata.get("migration_version"):
            target.unlink(missing_ok=True)
            raise ValueError("restored Alembic version does not match backup metadata")
    return {"restore_path": str(target), "integrity": "ok", "migration_version": version,
            "record_counts_match": True, "checksum_match": True}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backup", type=Path)
    parser.add_argument("marker", type=Path)
    parser.add_argument("--restore-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.backup, args.marker, args.restore_dir), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
