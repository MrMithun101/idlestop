"""Opt-in metadata only, with IMDSv2 and strict Google response headers.

Verified 2026-12-06:
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-identity-documents.html
https://docs.cloud.google.com/compute/docs/metadata/querying-metadata
"""

from __future__ import annotations

from idlestop.network import private_network
from idlestop.providers.base import identifier


def aws_identity() -> dict[str, str] | None:
    import httpx

    try:
        with (
            private_network(),
            httpx.Client(timeout=0.1, trust_env=False, follow_redirects=False) as client,
        ):
            response = client.put(
                "http://169.254.169.254/latest/api/token",
                headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
            )
            response.raise_for_status()
            token = response.text
            if not token or len(token) > 4096:
                return None
            response = client.get(
                "http://169.254.169.254/latest/dynamic/instance-identity/document",
                headers={"X-aws-ec2-metadata-token": token},
            )
            response.raise_for_status()
            if len(response.content) > 16384:
                return None
            data = response.json()
            return {
                "instance_id": identifier(data["instanceId"], r"i-[0-9a-f]{8,17}"),
                "region": identifier(data["region"], r"[a-z]{2}(?:-[a-z]+)+-\d+"),
                "instance_type": identifier(data["instanceType"], r"[a-z0-9.-]{1,64}"),
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return None


def gcp_identity() -> dict[str, str] | None:
    import httpx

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
                response = client.get(
                    "http://metadata.google.internal/computeMetadata/v1/" + path,
                    headers={"Metadata-Flavor": "Google"},
                )
                response.raise_for_status()
                if (
                    response.headers.get("Metadata-Flavor") != "Google"
                    or len(response.content) > 1024
                ):
                    return None
                values[key] = identifier(response.text.strip().rsplit("/", 1)[-1])
            return values
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError):
        return None
