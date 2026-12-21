"""Create a verified online SQLite backup and safe operational config archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = (ROOT / "docker-compose.yml", ROOT / "deploy")
EXCLUDED_NAMES = {".env", "codex", "chromium", "browser-profile", "oauth", "credentials"}


def db_file(url: str) -> Path:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        raise ValueError("backup source must be a file-backed SQLite URL")
    path = Path(url[len(prefix):])
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    if not path.is_file():
        raise FileNotFoundError("configured SQLite database file does not exist")
    return path


def backup_database(source: Path, output: Path) -> dict:
    target = sqlite3.connect(output)
    try:
        with sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, timeout=15) as origin:
            origin.backup(target, pages=256, sleep=0.05)
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError("backup integrity_check failed")
        tables = [row[0] for row in target.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        counts = {table: target.execute(f' SELECT count(*) FROM "{table}"').fetchone()[0] for table in tables}
        version = None
        if "alembic_version" in tables:
            version = target.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
            version = version[0] if version else None
        return {"integrity": integrity, "record_counts": counts, "migration_version": version}
    finally:
        target.close()


def safe_config_files(paths: list[Path]) -> list[Path]:
    selected = []
    for path in paths:
        if not path.exists():
            continue
        candidates = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        for candidate in candidates:
            if any(part.lower() in EXCLUDED_NAMES or part.lower().endswith(".env") for part in candidate.parts):
                continue
            if candidate.suffix.lower() in {".service", ".timer", ".conf", ".yml", ".yaml", ".toml", ".sh"}:
                selected.append(candidate)
    return selected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("/mnt/backup/blogpilot/automated"))
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--gpg-recipient", default=os.environ.get("BLOGPILOT_BACKUP_GPG_RECIPIENT", ""))
    args = parser.parse_args()
    if not args.database_url:
        parser.error("DATABASE_URL is required")
    args.output.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(args.output).free
    if free < 128 * 1024 * 1024:
        raise OSError("less than 128 MiB free in backup destination")
    source = db_file(args.database_url)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = args.output / f"blogpilot-{stamp}.sqlite3"
    marker = args.output / f"blogpilot-{stamp}.complete.json"
    partial = backup.with_suffix(".sqlite3.partial")
    try:
        validation = backup_database(source, partial)
        digest = hashlib.sha256(partial.read_bytes()).hexdigest()
        os.replace(partial, backup)
        config_files = safe_config_files(list(DEFAULT_CONFIG))
        config_archive = args.output / f"blogpilot-config-{stamp}.tar.gz.gpg"
        if args.gpg_recipient:
            with tempfile.TemporaryDirectory(prefix="blogpilot-config-") as temp:
                tar_path = Path(temp) / "config.tar.gz"
                with tarfile.open(tar_path, "w:gz") as archive:
                    for file in config_files:
                        archive.add(file, arcname=str(file.relative_to(ROOT)))
                with config_archive.open("wb") as encrypted:
                    subprocess.run(["gpg", "--batch", "--yes", "--encrypt", "--recipient", args.gpg_recipient,
                                    "--output", "-", str(tar_path)], check=True, stdout=encrypted,
                                   stdin=subprocess.DEVNULL, shell=False, timeout=60)
        metadata = {
            **validation, "backup_file": backup.name, "sha256": digest,
            "size_bytes": backup.stat().st_size, "created_at": datetime.now(UTC).isoformat(),
            "git_commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True, shell=False).stdout.strip(),
            "application_version": "0.1.0", "config_archive": config_archive.name if args.gpg_recipient else None,
        }
        marker.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            from app.db.session import SessionLocal
            from app.services.operational_events import record_event
            with SessionLocal() as db:
                record_event(db, event_key=f"backup-success:{stamp}", kind="BACKUP_SUCCEEDED",
                             severity="INFO", details=f"size_bytes={metadata['size_bytes']}")
                db.commit()
        except SQLAlchemyError as exc:
            print(f"backup event not recorded: {type(exc).__name__}", file=sys.stderr)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
        partial.unlink(missing_ok=True)
        try:
            from app.db.session import SessionLocal
            from app.services.operational_events import record_event
            with SessionLocal() as db:
                record_event(db, event_key=f"backup-failure:{stamp}", kind="BACKUP_FAILED",
                             severity="ERROR", details=type(exc).__name__)
                db.commit()
        except SQLAlchemyError as event_exc:
            print(f"failure event not recorded: {type(event_exc).__name__}", file=sys.stderr)
        print(f"backup failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
