"""Transient google-auth/REST adapter with a separate action-release handshake."""

from __future__ import annotations

from idlestop.providers.process import ProcessProvider, serve


class GcpHelperProvider(ProcessProvider):
    name = "gcp"
    module = "idlestop.providers.gcp_helper"

    def describe(self) -> str:
        return (
            f"GCP VM {self.identity['project']}/{self.identity['zone']}/{self.identity['instance']}"
        )


def main() -> None:
    from idlestop.providers.gcp import GcpProvider

    serve(GcpProvider)


if __name__ == "__main__":
    main()
