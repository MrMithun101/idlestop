import httpx
import pytest
from pydantic import ValidationError

from idlestop.config import Config
from idlestop.cost import PriceCatalog, local_provider
from idlestop.providers.base import ProviderError
from idlestop.providers.metadata import aws_identity, gcp_identity
from idlestop.providers.select import inventory_check, select_provider


def test_auto_default_is_local_only_and_none_always_offline(monkeypatch, respx_mock):
    monkeypatch.delenv("RUNPOD_POD_ID", raising=False)
    monkeypatch.delenv("CONTAINER_ID", raising=False)
    assert select_provider(Config()).name == "none"
    assert select_provider(Config(provider="none")).name == "none"
    assert len(respx_mock.calls) == 0
    monkeypatch.setenv("RUNPOD_POD_ID", "synthetic-pod")
    assert select_provider(Config()).name == "runpod"
    assert len(respx_mock.calls) == 0


def test_vast_local_detection_order_explicit_identity_and_unpriced_default(monkeypatch, respx_mock):
    monkeypatch.delenv("RUNPOD_POD_ID", raising=False)
    monkeypatch.setenv("CONTAINER_ID", "123456")
    monkeypatch.delenv("VAST_CONTAINERLABEL", raising=False)
    assert select_provider(Config()).name == local_provider("auto") == "none"
    assert select_provider(Config(provider="vast")).name == "vast"
    monkeypatch.setenv("VAST_CONTAINERLABEL", "synthetic-marker")
    assert select_provider(Config()).name == local_provider("auto") == "vast"
    assert select_provider(Config(providers={"allow_metadata_detection": True})).name == "vast"
    monkeypatch.setenv("RUNPOD_POD_ID", "synthetic-pod")
    assert select_provider(Config()).name == local_provider("auto") == "runpod"
    assert select_provider(Config(provider="vast")).name == "vast"
    assert select_provider(Config(provider="none")).name == "none"
    assert not respx_mock.calls  # Selection never contacts a cloud API.
    assert local_provider("auto", {"CONTAINER_ID": "0", "VAST_CONTAINERLABEL": "x"}) == "none"
    assert local_provider("auto", {"CONTAINER_ID": "123456", "VAST_CONTAINERLABEL": "  "}) == "none"
    assert PriceCatalog.bundled().resolve(["NVIDIA A100 80GB"], "vast").hourly is None


def test_vast_environment_name_only_config():
    assert Config().providers.vast.api_key_env == "CONTAINER_API_KEY"
    for value in ("secret-value", "Bearer synthetic", "", "1BAD"):
        with pytest.raises(ValidationError):
            Config(providers={"vast": {"api_key_env": value}})
    with pytest.raises(ValidationError):
        Config(providers={"vast": {"instance_id": "123456"}})


def test_aws_imdsv2_no_v1_fallback(respx_mock):
    route = respx_mock.put("http://169.254.169.254/latest/api/token").respond(
        200, text="synthetic-metadata-token"
    )
    document = respx_mock.get(
        "http://169.254.169.254/latest/dynamic/instance-identity/document",
        headers={"X-aws-ec2-metadata-token": "synthetic-metadata-token"},
    ).respond(
        200,
        json={
            "instanceId": "i-0123456789abcdef0",
            "region": "us-east-1",
            "instanceType": "g4dn.xlarge",
        },
    )
    result = aws_identity()
    assert result["instance_id"] == "i-0123456789abcdef0"
    assert route.call_count == 1 and document.call_count == 1
    assert route.calls.last.request.extensions["timeout"]["connect"] == 0.1
    route.respond(403)
    assert aws_identity() is None
    assert document.call_count == 1  # A denied token does not permit an IMDSv1 GET.


def test_gcp_metadata_requires_flavor_header(respx_mock):
    base = "http://169.254.169.254/computeMetadata/v1/"
    for path, value in {
        "project/project-id": "synthetic-project",
        "instance/zone": "projects/123/zones/us-central1-a",
        "instance/name": "synthetic-vm",
        "instance/id": "123456",
    }.items():
        respx_mock.get(base + path, headers={"Metadata-Flavor": "Google"}).respond(
            200, text=value, headers={"Metadata-Flavor": "Google"}
        )
    assert gcp_identity()["zone"] == "us-central1-a"
    respx_mock.get(base + "project/project-id", headers={"Metadata-Flavor": "Google"}).respond(
        200, text="synthetic-project"
    )
    assert gcp_identity() is None


def test_explicit_provider_failure_does_not_select_another_target(monkeypatch, respx_mock):
    monkeypatch.delenv("RUNPOD_POD_ID", raising=False)
    respx_mock.put("http://169.254.169.254/latest/api/token").mock(
        side_effect=httpx.ConnectTimeout("synthetic")
    )
    with pytest.raises(ProviderError, match="aws_local"):
        select_provider(Config(provider="aws"))
    vast = select_provider(Config(provider="vast"))
    assert vast.name == "vast" and not vast.check_credentials().success
    monkeypatch.setattr(
        "idlestop.providers.metadata.aws_identity",
        lambda **kwargs: {
            "instance_id": "i-0123456789abcdef0",
            "region": "us-east-1",
            "instance_type": "g4dn.xlarge",
        },
    )
    assert select_provider(Config(providers={"allow_metadata_detection": True})).name == "aws"
    monkeypatch.setattr("idlestop.providers.metadata.aws_identity", lambda **kwargs: None)
    monkeypatch.setattr(
        "idlestop.providers.metadata.gcp_identity",
        lambda **kwargs: {
            "instance": "synthetic",
            "zone": "synthetic",
            "project": "synthetic",
            "numeric_id": "123",
        },
    )
    assert select_provider(Config(providers={"allow_metadata_detection": True})).name == "gcp"
    assert select_provider(Config(provider="gcp")).name == "gcp"


@pytest.mark.parametrize(
    "visible,count,declared,valid",
    [
        (["GPU-0"], 1, [], True),
        (["GPU-0"], 2, [], False),
        (["GPU-0"], None, [], False),
        (["GPU-0"], None, ["GPU-0"], True),
        (["GPU-0"], 2, ["GPU-0"], False),
        (["GPU-0"], 1, ["GPU-1"], False),
        ([], 0, [], False),
        (["GPU-0", "GPU-0"], 2, [], False),
        (["MIG-0"], 1, [], False),
    ],
)
def test_full_machine_inventory_gate(visible, count, declared, valid):
    assert inventory_check(visible, count, declared)[0] == valid


def test_declared_inventory_config_rejects_duplicates_and_mig():
    for uuids in (["GPU-0", "GPU-0"], ["MIG-0"], ["not-a-uuid"]):
        with pytest.raises(ValidationError):
            Config(action={"full_machine_gpu_uuids": uuids})


@pytest.mark.parametrize("count", [True, False, 1.0, 0, -1, "1"])
@pytest.mark.parametrize("declared", [[], ["GPU-0"]])
def test_malformed_provider_count_cannot_be_overridden_by_declaration(count, declared):
    assert not inventory_check(["GPU-0"], count, declared)[0]


def test_metadata_response_size_is_bounded(respx_mock):
    respx_mock.put("http://169.254.169.254/latest/api/token").respond(200, content=b"x" * 5000)
    assert aws_identity() is None
    respx_mock.get("http://169.254.169.254/computeMetadata/v1/project/project-id").respond(
        200, content=b"x" * 2000, headers={"Metadata-Flavor": "Google"}
    )
    assert gcp_identity() is None


def test_slow_trickle_expires_shared_auto_detection_budget(monkeypatch, respx_mock):
    elapsed = [0.0]
    monkeypatch.delenv("RUNPOD_POD_ID", raising=False)
    monkeypatch.setattr("idlestop.providers.metadata.time.monotonic", lambda: elapsed[0])

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(20):
                elapsed[0] += 0.3
                yield b"x"

    respx_mock.put("http://169.254.169.254/latest/api/token").respond(200, stream=Trickle())
    selected = select_provider(Config(providers={"allow_metadata_detection": True}))
    assert selected.name == "none" and len(respx_mock.calls) == 1
    assert elapsed[0] < 1  # No second provider gets a fresh independent timeout budget.
