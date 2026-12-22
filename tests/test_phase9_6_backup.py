import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.session import Base
from app.models.records import OperationalEvent
from scripts.backup_sqlite import (
    backup_database,
    git_commit_value,
    record_backup_event,
    validate_destination,
)
from scripts.verify_restore import verify


def test_online_backup_integrity_counts_and_isolated_restore(tmp_path):
    source = tmp_path / "source.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE articles(id INTEGER PRIMARY KEY, title TEXT)")
        db.execute("CREATE TABLE alembic_version(version_num TEXT)")
        db.execute("INSERT INTO articles(title) VALUES ('fixture')")
        db.execute("INSERT INTO alembic_version VALUES ('0013_operational_events')")
        db.commit()
    backup = tmp_path / "backup.sqlite3"
    metadata = backup_database(source, backup)
    assert metadata["integrity"] == "ok"
    assert metadata["record_counts"]["articles"] == 1
    marker = tmp_path / "backup.complete.json"
    marker.write_text(json.dumps({"backup_file": backup.name,
        "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "record_counts": metadata["record_counts"],
        "migration_version": metadata["migration_version"]}), encoding="utf-8")
    restore_dir = tmp_path / "restore"
    restore_dir.mkdir(mode=0o700)
    result = verify(backup, marker, restore_dir)
    assert result["integrity"] == "ok" and result["record_counts_match"]


def test_restore_rejects_missing_marker_and_corrupt_checksum(tmp_path):
    backup = tmp_path / "backup.sqlite3"
    with sqlite3.connect(backup) as db:
        db.execute("CREATE TABLE sample(value TEXT)")
    marker = tmp_path / "marker.json"
    marker.write_text(json.dumps({"backup_file": backup.name, "sha256": "wrong",
                                  "record_counts": {}, "migration_version": None}), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        verify(backup, marker, tmp_path / "restore")
    with pytest.raises(ValueError, match="marker"):
        verify(backup, tmp_path / "missing.json", tmp_path / "restore")


def test_backup_requires_mounted_destination_and_scopes_output(tmp_path, monkeypatch):
    mount = tmp_path / "mount"
    mount.mkdir()
    monkeypatch.setattr(os.path, "ismount", lambda path: False)
    with pytest.raises(OSError, match="not mounted"):
        validate_destination(mount / "blogpilot", mount)

    monkeypatch.setattr(os.path, "ismount", lambda path: True)
    with pytest.raises(ValueError, match="inside the required mount"):
        validate_destination(tmp_path / "outside", mount)


def test_git_commit_metadata_uses_validated_full_hash_without_git_access():
    commit = "A" * 40
    assert git_commit_value(commit) == "a" * 40
    assert git_commit_value(None) == "unknown"
    with pytest.raises(ValueError, match="full 40- or 64-character"):
        git_commit_value("not-a-commit")


def test_backup_event_is_written_to_the_same_configured_database(tmp_path, monkeypatch):
    database = tmp_path / "live.sqlite3"
    url = f"sqlite:///{database.as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr("app.db.session.SessionLocal", sessionmaker(bind=engine))
    try:
        record_backup_event(url, event_key="backup-success:test", kind="BACKUP_SUCCEEDED",
                            severity="INFO", details="size_bytes=1")
        with sessionmaker(bind=engine)() as db:
            event = db.scalar(select(OperationalEvent).where(
                OperationalEvent.event_key == "backup-success:test"
            ))
        assert event is not None and event.kind == "BACKUP_SUCCEEDED"
    finally:
        engine.dispose()

    other = tmp_path / "different.sqlite3"
    other.touch()
    with pytest.raises(ValueError, match="must match"):
        record_backup_event(f"sqlite:///{other.as_posix()}", event_key="wrong-db",
                            kind="BACKUP_SUCCEEDED", severity="INFO", details="size_bytes=1")


def test_backup_unit_uses_dedicated_workdir_and_narrow_permissions():
    unit = Path("deploy/systemd/blogpilot-backup.service").read_text(encoding="utf-8")
    assert "User=blogpilot-backup" in unit
    assert "WorkingDirectory=/var/lib/blogpilot-backup/work" in unit
    assert "EnvironmentFile=/etc/blogpilot/backup.env" in unit
    assert "Environment=PYTHONPATH=/opt/blogpilot" in unit
    assert "Environment=PYTHONDONTWRITEBYTECODE=1" in unit
    assert "ProtectSystem=strict" in unit
    assert "ProtectHome=true" in unit
    assert "docker" not in next(line for line in unit.splitlines() if line.startswith("Group=")).lower()
    assert "ReadWritePaths=" in unit and "/var/lib/docker/volumes/blogpilot_data/_data" in unit
