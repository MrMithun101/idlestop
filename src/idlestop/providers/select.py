"""Selection respects local-only auto defaults and explicit metadata permission."""

from __future__ import annotations

import time

from idlestop.config import Config
from idlestop.providers.base import NoProvider, Provider, ProviderError
from idlestop.providers.generic import GenericProvider
from idlestop.providers.runpod import RunpodProvider
from idlestop.providers.vast import VastProvider


def select_provider(config: Config) -> Provider:
    choice = config.provider
    if choice == "none":
        return NoProvider()
    runpod = RunpodProvider(config.providers.runpod.api_key_env, config.action.mode)
    if choice == "runpod" or (choice == "auto" and runpod.detect()):
        return runpod
    vast = VastProvider(config.providers.vast.api_key_env, config.action.mode)
    if choice == "vast" or (choice == "auto" and vast.detect()):
        return vast
    if choice in ("auto", "aws", "gcp") and (
        choice != "auto" or config.providers.allow_metadata_detection
    ):
        from idlestop.providers.metadata import aws_identity, gcp_identity

        deadline = time.monotonic() + 0.8

        if choice in ("auto", "aws"):
            identity = aws_identity(deadline=deadline)
            if identity:
                from idlestop.providers.aws_helper import AwsHelperProvider

                return AwsHelperProvider(identity, config.action.mode)
            if choice == "aws":
                raise ProviderError("aws_local_imdsv2_identity_unavailable")
        if choice in ("auto", "gcp"):
            identity = gcp_identity(deadline=deadline)
            if identity:
                from idlestop.providers.gcp_helper import GcpHelperProvider

                return GcpHelperProvider(identity, config.action.mode)
            if choice == "gcp":
                raise ProviderError("gcp_local_metadata_identity_unavailable")
    command = (
        config.providers.generic.stop_command
        if config.action.mode == "stop"
        else config.providers.generic.terminate_command
    )
    generic = GenericProvider(command, config.action.mode)
    if choice == "generic" or (choice == "auto" and generic.detect()):
        return generic
    return NoProvider()


def inventory_check(
    uuids: list[str], assigned_count: int | None, declared: list[str]
) -> tuple[bool, str]:
    if (
        not uuids
        or len(set(uuids)) != len(uuids)
        or any(not item.startswith("GPU-") for item in uuids)
    ):
        return False, "unknown_or_mig_inventory"
    if declared and set(uuids) != set(declared):
        return False, "declared_full_machine_uuids_mismatch"
    if assigned_count is not None:
        if type(assigned_count) is not int or assigned_count < 1:
            return False, "invalid_provider_assigned_count"
        return (
            (True, "provider_assigned_count_matches")
            if len(uuids) == assigned_count
            else (False, "provider_assigned_count_mismatch")
        )
    return (
        (True, "operator_declared_full_machine_uuids")
        if declared
        else (False, "full_machine_inventory_unverified")
    )
