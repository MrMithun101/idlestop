"""ntfy plain UTF-8 POST to an explicitly configured topic."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from idlestop.notify.base import HttpNotifier, endpoint

# https://docs.ntfy.sh/publish/#picking-a-topic
# https://docs.ntfy.sh/publish/ (HTTP POST body publishing), verified 2026-12-06.
# Topic names are password-like secrets, not labels to print or persist.


class NtfyNotifier(HttpNotifier):
    name = "ntfy"

    def __init__(self, env_name: str, base_url: str = "https://ntfy.sh") -> None:
        super().__init__(env_name)
        self.base_url = base_url

    def request(
        self, value: str, message: str
    ) -> tuple[str, dict[str, object] | None, bytes | None]:
        base = endpoint(self.base_url, allow_loopback_http=True)
        parsed = urlsplit(base)
        if parsed.query or not re.fullmatch(r"[-_A-Za-z0-9]{1,64}", value):
            raise ValueError("invalid ntfy topic or base URL")
        return base.rstrip("/") + "/" + value, None, message.encode("utf-8")
