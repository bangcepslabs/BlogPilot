import hashlib
import json
import sqlite3

import pytest

from scripts.backup_sqlite import backup_database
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
    result = verify(backup, marker, tmp_path / "restore")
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
