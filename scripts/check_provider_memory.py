"""Offline SDK/auth RSS smoke checks. All credentials and responses are synthetic."""

from __future__ import annotations

import argparse
import json
import os
import resource
import socket
import subprocess
import sys
from pathlib import Path


def peak_bytes() -> int:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def deny_network(*args, **kwargs):
    raise AssertionError("This memory check must not access any network")


def child(provider: str) -> None:
    socket.socket.connect = deny_network
    if provider == "aws":
        import boto3
        from botocore.stub import Stubber

        from idlestop.providers.aws import AwsProvider

        identity = {
            "instance_id": "i-0123456789abcdef0",
            "instance_type": "g4dn.xlarge",
            "region": "us-east-1",
        }
        client = boto3.client(
            "ec2",
            region_name="us-east-1",
            aws_access_key_id="synthetic-access",
            aws_secret_access_key="synthetic-secret",
        )
        with Stubber(client) as stub:
            stub.add_response(
                "describe_instances",
                {
                    "Reservations": [
                        {
                            "Instances": [
                                {
                                    "InstanceId": identity["instance_id"],
                                    "InstanceType": identity["instance_type"],
                                    "RootDeviceType": "ebs",
                                    "State": {"Name": "running"},
                                }
                            ]
                        }
                    ]
                },
            )
            stub.add_response(
                "describe_instance_types",
                {
                    "InstanceTypes": [
                        {
                            "InstanceType": identity["instance_type"],
                            "GpuInfo": {"Gpus": [{"Count": 1}]},
                        }
                    ]
                },
            )
            stub.add_client_error(
                "stop_instances",
                "DryRunOperation",
                expected_params={"InstanceIds": [identity["instance_id"]], "DryRun": True},
            )
            assert AwsProvider(identity, client=client).stop(dry=True).success
            stub.assert_no_pending_responses()
    else:
        import google.auth._default
        import httpx
        from google.oauth2.credentials import Credentials

        from idlestop.providers.gcp import GcpProvider

        def synthetic_transport(self, request):
            if request.url.path.endswith("/testIamPermissions"):
                data = {"permissions": ["compute.instances.stop"]}
            else:
                assert request.method == "GET", "No stop mutation is permitted in this check"
                data = {
                    "id": "123",
                    "name": "synthetic",
                    "status": "RUNNING",
                    "guestAccelerators": [{"acceleratorCount": 1}],
                    "disks": [],
                }
            return httpx.Response(200, json=data, request=request)

        httpx.HTTPTransport.handle_request = synthetic_transport
        provider_object = GcpProvider(
            {
                "project": "synthetic-project",
                "zone": "us-central1-a",
                "instance": "synthetic",
                "numeric_id": "123",
            },
            credentials=Credentials("synthetic-token"),
        )
        assert provider_object.stop(dry=True).success
        assert google.auth._default
    print(
        json.dumps(
            {
                "provider": provider,
                "peak_rss_bytes": peak_bytes(),
                "network": "blocked; synthetic SDK/HTTP checks only",
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", choices=["aws", "gcp"])
    args = parser.parse_args()
    if args.child:
        child(args.child)
        return
    import httpx

    from idlestop import __version__
    from idlestop.cli import app

    socket.socket.connect = deny_network
    # Keep the full CLI and ordinary HTTPX/TLS construction in the parent baseline.
    client = httpx.Client(trust_env=False)
    environment = {
        **os.environ,
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
    }
    environment.pop("AWS_PROFILE", None)
    environment.pop("AWS_DEFAULT_PROFILE", None)
    measurements = {}
    try:
        for provider in ("aws", "gcp"):
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--child", provider],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
                env=environment,
            )
            measurements[provider] = json.loads(result.stdout)
        resident = peak_bytes()
        assert "boto3" not in sys.modules and "google.auth" not in sys.modules
        report = {
            "kind": "offline configured provider memory smoke; not a CPU-duration benchmark",
            "idlestop_version": __version__,
            "platform": sys.platform,
            "python": sys.version,
            "cli_command_count": len(app.registered_commands),
            "resident_cli_tls_peak_rss_bytes": resident,
            "aws_helper_sdk_peak_rss_bytes": measurements["aws"]["peak_rss_bytes"],
            "aws_combined_peak_upper_bound_bytes": resident + measurements["aws"]["peak_rss_bytes"],
            "gcp_helper_auth_peak_rss_bytes": measurements["gcp"]["peak_rss_bytes"],
            "gcp_combined_peak_upper_bound_bytes": resident + measurements["gcp"]["peak_rss_bytes"],
            "resident_limit_bytes": 60_000_000,
            "resident_budget_pass": resident < 60_000_000,
            "combined_method": "sum of separately measured parent/helper high-water marks; "
            "upper bound, not a sampled simultaneous peak",
            "network": "blocked; all SDK/HTTP responses synthetic",
        }
        print(json.dumps(report, indent=2))
        assert report["resident_budget_pass"]
    finally:
        client.close()


if __name__ == "__main__":
    main()
