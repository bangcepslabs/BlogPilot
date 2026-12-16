"""Print fresh local values for ADMIN_PASSWORD_HASH, APP_SESSION_SECRET and WORKER_TOKEN."""

import getpass
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.security import hash_password

password = getpass.getpass("New local BlogPilot admin password: ")
if len(password) < 14:
    raise SystemExit("Use a password of at least 14 characters.")
print("ADMIN_PASSWORD_HASH='" + hash_password(password) + "'")
print("APP_SESSION_SECRET=" + secrets.token_urlsafe(48))
print("WORKER_TOKEN=" + secrets.token_urlsafe(32))
