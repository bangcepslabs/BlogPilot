"""Create a verified online SQLite backup and safe operational config archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.version import APP_VERSION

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
            try:
                candidate.resolve().relative_to(ROOT)
            except ValueError:
                continue
            if any(part.lower() in EXCLUDED_NAMES or part.lower().endswith(".env") for part in candidate.parts):
                continue
            if candidate.suffix.lower() in {".service", ".timer", ".conf", ".yml", ".yaml", ".toml", ".sh"}:
                selected.append(candidate)
    return selected


def validate_destination(output: Path, required_mount: Path) -> None:
    mount = required_mount.resolve()
    destination = output.resolve()
    if not mount.is_dir() or not os.path.ismount(mount):
        raise OSError("required backup filesystem is not mounted")
    if destination != mount and mount not in destination.parents:
        raise ValueError("backup destination must be inside the required mount")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if output.stat().st_mode & 0o077:
        raise PermissionError("backup destination must not grant group or other access")


def git_commit_value(value: str | None) -> str:
    if value is None or value == "":
        return "unknown"
    if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", value):
        raise ValueError("BLOGPILOT_GIT_COMMIT must be a full 40- or 64-character commit id")
    return value.lower()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def record_backup_event(database_url: str, *, event_key: str, kind: str,
                        severity: str, details: str) -> None:
    configured_url = os.environ.get("DATABASE_URL", "")
    if not configured_url or db_file(configured_url).resolve() != db_file(database_url).resolve():
        raise ValueError("backup event database must match the source database")
    from app.db.session import SessionLocal
    from app.services.operational_events import record_event

    with SessionLocal() as db:
        record_event(db, event_key=event_key, kind=kind, severity=severity, details=details)
        db.commit()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("/mnt/backup/blogpilot/automated"))
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--gpg-recipient", default=os.environ.get("BLOGPILOT_BACKUP_GPG_RECIPIENT", ""))
    parser.add_argument("--require-mounted-at", type=Path, default=Path("/mnt/backup"))
    args = parser.parse_args()
    if not args.database_url:
        parser.error("DATABASE_URL is required")
    if not os.environ.get("DATABASE_URL"):
        parser.error("DATABASE_URL must identify the same live database used for backup events")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup = marker = partial = marker_partial = config_partial = None
    try:
        validate_destination(args.output, args.require_mounted_at)
        free = shutil.disk_usage(args.output).free
        if free < 128 * 1024 * 1024:
            raise OSError("less than 128 MiB free in backup destination")
        source = db_file(args.database_url)
        if source.resolve() != db_file(os.environ["DATABASE_URL"]).resolve():
            raise ValueError("backup source and backup event database differ")
        git_commit = git_commit_value(os.environ.get("BLOGPILOT_GIT_COMMIT"))
        backup = args.output / f"blogpilot-{stamp}.sqlite3"
        marker = args.output / f"blogpilot-{stamp}.complete.json"
        partial = backup.with_suffix(".sqlite3.partial")
        if any(path.exists() for path in (backup, marker, partial)):
            raise FileExistsError("refusing to overwrite an existing backup artifact")
        validation = backup_database(source, partial)
        partial.chmod(0o600)
        digest = sha256_file(partial)
        os.replace(partial, backup)
        config_files = safe_config_files(list(DEFAULT_CONFIG))
        config_archive = args.output / f"blogpilot-config-{stamp}.tar.gz.gpg"
        if args.gpg_recipient:
            config_partial = config_archive.with_suffix(config_archive.suffix + ".partial")
            with tempfile.TemporaryDirectory(prefix="blogpilot-config-") as temp:
                tar_path = Path(temp) / "config.tar.gz"
                with tarfile.open(tar_path, "w:gz") as archive:
                    for file in config_files:
                        archive.add(file, arcname=str(file.relative_to(ROOT)))
                with config_partial.open("wb") as encrypted:
                    subprocess.run(["gpg", "--batch", "--yes", "--encrypt", "--recipient", args.gpg_recipient,
                                    "--output", "-", str(tar_path)], check=True, stdout=encrypted,
                                   stdin=subprocess.DEVNULL, shell=False, timeout=60)
            config_partial.chmod(0o600)
            os.replace(config_partial, config_archive)
        metadata = {
            **validation, "backup_file": backup.name, "sha256": digest,
            "size_bytes": backup.stat().st_size, "created_at": datetime.now(UTC).isoformat(),
            "git_commit": git_commit,
            "application_version": APP_VERSION, "config_archive": config_archive.name if args.gpg_recipient else None,
        }
        record_backup_event(args.database_url, event_key=f"backup-success:{stamp}", kind="BACKUP_SUCCEEDED",
                            severity="INFO", details=f"size_bytes={metadata['size_bytes']}")
        marker_partial = marker.with_suffix(marker.suffix + ".partial")
        marker_partial.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        marker_partial.chmod(0o600)
        os.replace(marker_partial, marker)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error, SQLAlchemyError) as exc:
        if partial is not None:
            partial.unlink(missing_ok=True)
        if marker_partial is not None:
            marker_partial.unlink(missing_ok=True)
        if config_partial is not None:
            config_partial.unlink(missing_ok=True)
        try:
            record_backup_event(args.database_url, event_key=f"backup-failure:{stamp}", kind="BACKUP_FAILED",
                                severity="ERROR", details=type(exc).__name__)
        except SQLAlchemyError as event_exc:
            print(f"failure event not recorded: {type(event_exc).__name__}", file=sys.stderr)
        except (OSError, ValueError) as event_exc:
            print(f"failure event not recorded: {type(event_exc).__name__}", file=sys.stderr)
        print(f"backup failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
