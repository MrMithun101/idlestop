"""Discord webhook with server confirmation and mentions disabled."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from idlestop.notify.base import HttpNotifier, endpoint

# https://docs.discord.com/developers/resources/webhook#execute-webhook
# Verified 2026-12-06. wait=true asks for server confirmation; it is not phone-delivery proof.


class DiscordNotifier(HttpNotifier):
    name = "discord"

    def request(
        self, value: str, message: str
    ) -> tuple[str, dict[str, object] | None, bytes | None]:
        url = endpoint(
            value, {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}
        )
        parsed = urlsplit(url)
        if "/webhooks/" not in parsed.path:
            raise ValueError("invalid Discord webhook")
        query = dict(parse_qsl(parsed.query))
        query["wait"] = "true"
        url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))
        return url, {"content": message, "allowed_mentions": {"parse": []}}, None
