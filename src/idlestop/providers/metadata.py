"""Opt-in metadata only, with IMDSv2 and strict Google response headers.

Verified 2026-12-06:
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-identity-documents.html
https://docs.cloud.google.com/compute/docs/metadata/querying-metadata
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from idlestop.network import private_network
from idlestop.providers.base import identifier

if TYPE_CHECKING:
    import httpx


def _read(
    client: httpx.Client,
    method: str,
    url: str,
    headers: dict[str, str],
    limit: int,
    deadline: float,
) -> tuple[bytes, dict[str, str]]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ValueError("metadata deadline exceeded")
    with client.stream(method, url, headers=headers, timeout=min(0.1, remaining / 4)) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            if time.monotonic() >= deadline:
                raise ValueError("metadata deadline exceeded")
            if len(body) + len(chunk) > limit:
                raise ValueError("metadata response too large")
            body.extend(chunk)
        return bytes(body), dict(response.headers)


def aws_identity(deadline: float | None = None) -> dict[str, str] | None:
    import httpx

    deadline = time.monotonic() + 0.8 if deadline is None else deadline
    try:
        with (
            private_network(),
            httpx.Client(timeout=0.1, trust_env=False, follow_redirects=False) as client,
        ):
            token_body, _ = _read(
                client,
                "PUT",
                "http://169.254.169.254/latest/api/token",
                {"X-aws-ec2-metadata-token-ttl-seconds": "60"},
                4096,
                deadline,
            )
            token = token_body.decode()
            if not token:
                return None
            document, _ = _read(
                client,
                "GET",
                "http://169.254.169.254/latest/dynamic/instance-identity/document",
                {"X-aws-ec2-metadata-token": token},
                16384,
                deadline,
            )
            data = json.loads(document)
            return {
                "instance_id": identifier(data["instanceId"], r"i-[0-9a-f]{8,17}"),
                "region": identifier(data["region"], r"[a-z]{2}(?:-[a-z]+)+-\d+"),
                "instance_type": identifier(data["instanceType"], r"[a-z0-9.-]{1,64}"),
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return None


def gcp_identity(deadline: float | None = None) -> dict[str, str] | None:
    import httpx

    deadline = time.monotonic() + 0.8 if deadline is None else deadline
    try:
        with (
            private_network(),
            httpx.Client(timeout=0.1, trust_env=False, follow_redirects=False) as client,
        ):
            values = {}
            for key, path in {
                "project": "project/project-id",
                "zone": "instance/zone",
                "instance": "instance/name",
                "numeric_id": "instance/id",
            }.items():
                body, headers = _read(
                    client,
                    "GET",
                    # Documented IPv4 endpoint avoids an off-cloud DNS stall.
                    # https://docs.cloud.google.com/compute/docs/metadata/querying-metadata
                    "http://169.254.169.254/computeMetadata/v1/" + path,
                    {"Metadata-Flavor": "Google"},
                    1024,
                    deadline,
                )
                if headers.get("metadata-flavor") != "Google":
                    return None
                values[key] = identifier(body.decode().strip().rsplit("/", 1)[-1])
            return values
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError):
        return None
