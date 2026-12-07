# Providers

The action target is the **local pod/VM**, pinned from its local runtime identity. There is no arbitrary remote instance-ID setting. Dry run remains the default; only explicit enforcement can call a real action. `idlestop stop` stops monitoring, not the machine.

## Detection and network consent

| Setting | Allowed discovery |
| --- | --- |
| `provider: auto` (default) | Local RunPod environment first, then Vast's two local markers, then an explicitly configured Generic action; no metadata probes by default |
| `auto` plus `providers.allow_metadata_detection: true` | RunPod, Vast local markers, AWS IMDSv2, GCP metadata, Generic; metadata probes share a 0.8-second budget |
| Explicit `runpod` | Local `RUNPOD_POD_ID`; selected RunPod API traffic for checks/actions |
| Explicit `aws` / `gcp` | That provider's local metadata, configured standard authentication, and provider API traffic |
| Explicit `generic` | Only the selected user command, on enforcement; no built-in provider HTTP |
| `none` | Dry-run monitoring only |
| Explicit `vast` | Local numeric `CONTAINER_ID`; selected Vast API traffic for checks/actions; label unnecessary for explicit selection |

Metadata probes use short timeouts, bounded bodies, no ambient proxies/redirects, and a shared monotonic deadline. GCP uses its documented IPv4 endpoint to avoid DNS stalls. Scheduling delays are still possible. A failed explicit identity lookup never falls back to acting on another provider.

Normal `doctor` checks an explicitly selected provider. For local-only auto detection, use `doctor --check-provider` to opt into its credential check; enabling auto metadata still requires its config permission. `doctor --mock` never checks cloud credentials. Notification tests always require `--test-notification`.

## Complete assigned GPU inventory

Before enforcement, visible unique physical GPU UUIDs must match the provider's assigned GPU count. A supplied count must be a positive integer; booleans, fractions, strings and nonpositive values are invalid and cannot be overridden by a UUID declaration. If a count is unavailable, an explicit operator declaration can supply the action target's full inventory:

```yaml
action:
  full_machine_gpu_uuids: []
```

Populate that list only after independently verifying **all GPUs assigned to the pod/VM that will be stopped**. Do not blindly copy a restricted container's visible list. Any declaration must match the observed UUID set exactly; a known provider count must match too. A declaration cannot override a conflicting count. MIG/unknown/duplicate/incomplete readings block enforcement. For RunPod, the scope is the pod's assigned GPUs, not other tenants' GPUs on its physical server.

Generic needs that declaration because a user command supplies no independent assigned count. Missing count is never replaced with the visible count or Vast's local `GPU_COUNT`. For Vast, the scope is all GPUs assigned to the local instance, not other tenants on the physical server. Missing required keep-alive process visibility or utilization still blocks action even with a declaration.

## Live-validation status

| Adapter | Automated acceptance | Real GPU/provider acceptance |
| --- | --- | --- |
| RunPod | Mocked APIs/telemetry pass | Pending owner-run trial; supervised beta target |
| AWS EC2 | Mocked SDK/metadata pass | Pending |
| GCP Compute Engine | Mocked REST/auth pass | Pending |
| Vast.ai Docker | Mocked HTTP/telemetry pass | Pending |
| Generic | Harmless local command and guard tests pass | Operator-specific machine action pending |

The [beta evidence record](beta-results.md) distinguishes planned, failed, inconclusive and observed outcomes. No provider is labeled live-tested merely because the adapter or packaging checks pass.

## RunPod

Set `provider: runpod` and make the API key available under the configured environment-variable name, normally `RUNPOD_API_KEY`. Never store its value in YAML. `RUNPOD_POD_ID` pins the local target; the [runtime variables reference](https://docs.runpod.io/pods/templates/environment-variables) documents both values.

The verified [REST v2 schema](https://api.runpod.io/v2/openapi.json) defines:

| Operation | Request |
| --- | --- |
| Check local pod/state/assignment | `GET https://api.runpod.io/v2/pods/{id}` |
| Stop | `POST /v2/pods/{id}/action` with `{"action":"stop"}` |
| Terminate | `DELETE /v2/pods/{id}` |

The [API overview](https://docs.runpod.io/api-reference-v2/overview) marks REST v1 unavailable. Checks validate identity, running state, unlocked status, allowed action, and assigned count when supplied. A successful GET proves read access, **not mutation permission**; RunPod has no documented stop dry-run endpoint. `provider.stop(dry=True)` therefore sends no stop/delete mutation. The live checklist must verify actual action permission.

Per [pod lifecycle](https://docs.runpod.io/pods/manage-pods) and [storage guidance](https://docs.runpod.io/pods/storage/types), stopping clears container disk, while volume disk survives and remains billable; network volumes persist independently. Terminating deletes pod-local persistent storage. Keep checkpoints and state on verified persistent storage, and back up important data. Restart availability can differ. Do not treat “stop” as preserving the entire root filesystem or ending all charges.

## AWS EC2

Install the optional SDK in your environment:

```sh
python -m pip install -e '.[aws]'
```

Select `provider: aws`. [IMDSv2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html) supplies the local identity; there is no IMDSv1 fallback. The adapter uses the standard boto3 credential chain/instance role. Configured credential-chain plugins can run user code or contact authentication services; review that configuration as you would for the AWS CLI.

Checks require `ec2:DescribeInstances` and ordinarily `ec2:DescribeInstanceTypes` to verify identity/type and assigned GPUs. If type lookup is unavailable, the explicit full-machine UUID declaration is required. [StopInstances](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/stop_instances.html) / [TerminateInstances](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/terminate_instances.html) use `DryRun=True` to test the corresponding permission: only `DryRunOperation` is success. Actual requests disable SDK retries and never request forced or skipped-OS shutdown.

Stop supports EBS-backed instances. [Spot](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-spot-instances-request.html) is warned; stop requires a persistent Spot request without a launch group, and AWS can still reject operational conditions. Instance-store data is lost on stop; retained EBS/IP resources can remain billable. An alternative OS shutdown command depends on [instance-initiated shutdown behavior](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Using_ChangingInstanceInitiatedShutdownBehavior.html); idlestop does not silently substitute it for the EC2 API.

## GCP Compute Engine

```sh
python -m pip install -e '.[gcp]'
```

Select `provider: gcp`. The [metadata API](https://docs.cloud.google.com/compute/docs/metadata/querying-metadata) pins project, zone, instance name, and numeric ID, requiring the Google response header. The adapter uses optional google-auth Application Default Credentials through HTTPX, not the full Compute SDK.

The setup check reads the VM and calls [testIamPermissions](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/testIamPermissions) for `compute.instances.stop` or `compute.instances.delete`. A real action calls [instances.stop](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/stop) or [instances.delete](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/delete). A request UUID is reused only for retries of the same intent; a new idle episode gets a new UUID.

Returned Operations are validated for target, status and immediate errors. Pending Operations mean acceptance, not confirmed shutdown; later asynchronous failure is not established by the local acknowledgement. Spot/preemptible status is warned. Stop with Local SSD is blocked: [preserve/discard behavior](https://docs.cloud.google.com/compute/docs/instances/stop-start-instance) requires a separate data policy, so no implicit discard flag is sent. Missing/malformed disk lists and unfamiliar disk types block actions too. The [instance GET schema](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/get) documents PERSISTENT as the default when an individual disk omits its type; that default remains supported. Persistent resources can remain billable.

## Vast.ai

Available in **0.1.1**, following development in `0.1.1.dev8`. Historical TestPyPI 0.1.0 has no Vast adapter. No Vast SDK/extra is required.

```yaml
provider: vast
providers:
  vast:
    api_key_env: CONTAINER_API_KEY
```

The [Docker environment](https://docs.vast.ai/guides/instances/docker-environment) supplies `CONTAINER_ID` and the per-instance `CONTAINER_API_KEY`. Auto detection requires a positive ASCII decimal ID (1–20 digits, no leading zero) **and** nonempty `VAST_CONTAINERLABEL`; it makes no network request. RunPod takes priority when both providers' markers exist. Explicit Vast needs the local ID but not the label. The ID is pinned at adapter creation and compared to the API's integer ID before actions. There is no remote ID setting. The label is a presence marker, not API identity evidence; it is never logged or used as a target.

Only the configured credential environment variable is read. There is no fallback to `VAST_API_KEY`, CLI key files, account-wide key discovery or key regeneration. Custom images/SSH/tmux shells may lack runtime variables: propagate only the necessary variables from a trusted local source. Do not dump the environment into files. The [key guide](https://docs.vast.ai/guides/reference/api-keys) describes permissions; a GET proves read access only, not permission to stop or destroy.

The official [show](https://docs.vast.ai/api-reference/instances/show-instance), [manage](https://docs.vast.ai/api-reference/instances/manage-instance) and [destroy](https://docs.vast.ai/api-reference/instances/destroy-instance) references define these operations:

| Operation | Request to `https://console.vast.ai` | Required response |
| --- | --- | --- |
| Check | `GET /api/v0/instances/{id}/` | HTTP 200, `instances` is a single object, matching integer `id` |
| Stop | `PUT /api/v0/instances/{id}/`, `{"state":"stopped"}` | HTTP 200, `success` is boolean `true` |
| Terminate | `DELETE /api/v0/instances/{id}/` | HTTP 200, `success` is boolean `true` |

The API reference omits the trailing slash; this adapter follows the current [official CLI's single-instance paths](https://github.com/vast-ai/vast-cli/blob/fbbe4c2b6058dc0908a0681bc593b62ae609133c/vastai/api/instances.py), whose [client](https://github.com/vast-ai/vast-cli/blob/fbbe4c2b6058dc0908a0681bc593b62ae609133c/vastai/api/client.py) prepends `/api/v0`. Redirects fail closed rather than forwarding the bearer credential. No list, search, start, recycle, bulk action or alternate host is used. JSON responses are bounded to 1 MiB; raw responses (which can contain Jupyter tokens/environment values) and provider error bodies are never logged.

A new action requires `actual_status`, `intended_status`, `cur_state` and `next_state` all equal to `running`; missing, transitional or unfamiliar states block it. `num_gpus` is the independent assigned count when supplied; malformed/zero values block, and a missing/null count needs an independently verified full UUID declaration. `test-stop` uses GET only, runs the real configured hook and cannot prove action permission. Every real attempt consumes a fresh preflight after the warning/hook and fresh telemetry/control checks.

An ambiguous stop is rechecked before any retry. Only after this adapter's own attempt in the same idle episode can matching `intended_status: stopped` reconcile acceptance without another PUT. It remains **unconfirmed shutdown**. A 404 after a timed-out DELETE does not prove deletion and blocks further sends. No automatic stop-to-destroy fallback exists. Explicit termination retains both the mode and per-start acknowledgement gates. Accepted requests use the existing capped estimate, not verified billing savings; a lost acknowledgement creates no invented savings.

Per [instance management](https://docs.vast.ai/guides/instances/manage-instances), stop preserves instance data and releases GPU reservation, but storage remains billable and restart depends on GPU availability. Destroy permanently deletes instance data. Back up checkpoints/state independently. Current automated acceptance uses synthetic credentials/intercepted HTTP only; follow the [manual Vast checklist](manual-vast-check.md) for real container identity, permissions, assigned inventory, storage, restart and console verification. VM/serverless environments without the documented container identity are not covered by this adapter.

## Generic commands and Lambda

```yaml
provider: generic
providers:
  generic:
    stop_command: null
    terminate_command: null
```

Configure the command for the selected action, using environment references inside scripts for secrets. Terminate additionally requires both `action.mode: terminate` and the exact CLI acknowledgement. Generic never reuses a stop command for deletion. Commands run as the current user via `/bin/sh -c`, with a 30-second limit, process-group cancellation, no implicit sudo, and no automatic retries. Successful exit is only an accepted local command, not verified cloud shutdown. The operator owns semantics, permissions, persistence, and billing effects.

NOOP checks never execute either Generic action command; they can only establish that the selected command is configured. The separately configured **pre-stop hook does execute** during `test-stop`.

The official [Lambda lifecycle guide](https://docs.lambda.ai/public-cloud/on-demand/creating-managing-instances/) says instances can be launched/restarted/terminated, not suspended, and guest OS shutdown leaves billing running. There is no built-in Lambda stop adapter. A Lambda workflow needs a deliberately configured termination command and backups; do not use a generic OS poweroff as a billing fix.

## Acceptance, retries and memory

Provider JSON and GCP authentication bodies have a **three-second elapsed reading budget** plus the existing 1 MiB size cap and HTTPX inactivity timeouts. Checks run between decoded chunks and at EOF; they cannot interrupt DNS, headers, decoding or a socket read in progress. This is not a hard total request deadline. A body timeout after dispatch is delivery unknown, with target/state rechecked before a permitted retry. See the [HTTPX timeout semantics](https://www.python-httpx.org/advanced/timeouts/).

The monitor rechecks telemetry, controls and provider identity/inventory before each real attempt. Transient cloud failures have at most three total attempts, with 1/2-second backoff and state reconciliation first. Generic commands are not blindly retried. Unknown/ambiguous delivery is recorded without inventing savings. A dispatched cloud request cannot be recalled by a later cancel.

AWS SDK and GCP auth/REST run in transient helper processes. A helper returns a nonmutating check, then requires a second message after fresh sampling before performing the real action. Credentials are inherited, never passed in argv or stored in protocol output. The resident monitor stays lean; **helper and combined memory can exceed 60 MB transiently**, as explicitly approved and separately measured in the Phase 3 report. This does not make aggregate memory free.

RunPod/AWS/GCP/Lambda sources were checked on 2026-12-06; Vast sources on 2026-12-07. Automated tests use mocked HTTP, synthetic auth and botocore Stubber only. Real driver compatibility, permissions, disk persistence, restart availability and actual shutdown require the [RunPod](manual-runpod-check.md) or [Vast](manual-vast-check.md) manual checklist for that provider.
