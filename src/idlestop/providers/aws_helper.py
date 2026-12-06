"""Transient boto3 adapter; the second handshake message authorizes the action."""

from __future__ import annotations

from idlestop.providers.process import ProcessProvider, serve


class AwsHelperProvider(ProcessProvider):
    name = "aws"
    module = "idlestop.providers.aws_helper"

    def describe(self) -> str:
        return f"AWS EC2 {self.identity['instance_id']} in {self.identity['region']}"


def main() -> None:
    from idlestop.providers.aws import AwsProvider

    serve(AwsProvider)


if __name__ == "__main__":
    main()
