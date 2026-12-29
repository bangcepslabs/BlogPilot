"""Optional, fail-open Discord webhook notifications for operational events."""

from __future__ import annotations

import logging
import re
import threading
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)
_WEBHOOK_PATH = re.compile(r"^/api/webhooks/[0-9]{5,24}/[A-Za-z0-9._-]{20,200}$")


def _allowed_webhook(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and parsed.hostname in {"discord.com", "discordapp.com"}
            and parsed.port in {None, 443}
            and parsed.username is None
            and parsed.password is None
            and _WEBHOOK_PATH.fullmatch(parsed.path) is not None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def webhook_configured(value: str) -> bool:
    return _allowed_webhook(value.strip())


def _post(webhook_url: str, payload: dict) -> None:
    try:
        response = httpx.post(
            webhook_url,
            json=payload,
            timeout=httpx.Timeout(4.0, connect=2.0),
            follow_redirects=False,
            headers={"User-Agent": "BlogPilot/operations-notifier"},
        )
        if response.status_code < 200 or response.status_code >= 300:
            logger.warning("Discord notification was rejected (HTTP %s)", response.status_code)
    except Exception as exc:  # noqa: BLE001 - alerts must never affect the main pipeline
        logger.warning("Discord notification failed (%s)", type(exc).__name__)


class DiscordWebhookAlertSink:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def emit(self, payload: dict) -> bool:
        if not _allowed_webhook(self.webhook_url):
            logger.warning("Discord notifications are enabled but the webhook URL is invalid")
            return False
        # Keep outbound I/O off the transaction and request path. The event is
        # durable before this daemon thread attempts delivery.
        threading.Thread(
            target=_post,
            args=(self.webhook_url, payload),
            name="blogpilot-discord-notification",
            daemon=True,
        ).start()
        return True
