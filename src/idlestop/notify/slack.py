"""Slack incoming webhook: JSON text, plain `ok` acknowledgement."""

from __future__ import annotations

from idlestop.notify.base import HttpNotifier, endpoint

# https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/
# Verified 2026-12-06. The webhook URL is a secret; never include it in logs.


class SlackNotifier(HttpNotifier):
    name = "slack"

    def request(
        self, value: str, message: str
    ) -> tuple[str, dict[str, object] | None, bytes | None]:
        url = endpoint(value, {"hooks.slack.com", "hooks.slack-gov.com"})
        if "/services/" not in url:
            raise ValueError("invalid Slack webhook")
        return url, {"text": message}, None
