"""Responsive effect orchestration: fresh observations authorize each dispatch."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, Union

from idlestop.clock import Clock
from idlestop.config import Config
from idlestop.cost import PriceQuote, dollars, usd
from idlestop.detector import Detection
from idlestop.hooks import Command
from idlestop.notify.base import Dispatcher, Notifier
from idlestop.policy import EnforcePolicy, State, Transition
from idlestop.providers.base import CheckResult, Provider, StopResult
from idlestop.providers.generic import GenericProvider
from idlestop.providers.select import inventory_check
from idlestop.storage import Storage

Outcome = Union[CheckResult, StopResult]


class Worker(Protocol):
    kind: str | None

    def submit(self, kind: str, work: Callable[[], Outcome]) -> bool: ...
    def poll(self) -> tuple[str, Outcome] | None: ...
    def cancel(self) -> None: ...
    def close(self) -> None: ...


class ActionWorker:
    """At most one operation; provider work cannot block the sampling loop."""

    def __init__(self) -> None:
        self.kind: str | None = None
        self.results: queue.Queue[tuple[str, Outcome]] = queue.Queue(maxsize=1)
        self.permit = threading.Event()
        self.thread: threading.Thread | None = None

    def submit(self, kind: str, work: Callable[[], Outcome]) -> bool:
        if self.kind is not None:
            return False
        self.kind = kind
        permit = self.permit = threading.Event()
        permit.set()

        def run() -> None:
            try:
                if permit.is_set():
                    result = work()
                else:
                    result = StopResult(False, "cancelled_before_dispatch")
            except Exception:
                result = (
                    CheckResult(False, "provider_internal_error")
                    if kind != "stop"
                    else StopResult(False, "provider_internal_error_delivery_unknown")
                )
            self.results.put((kind, result))

        self.thread = threading.Thread(target=run, name="idlestop-provider", daemon=True)
        self.thread.start()
        return True

    def poll(self) -> tuple[str, Outcome] | None:
        try:
            result = self.results.get_nowait()
        except queue.Empty:
            return None
        self.kind = None
        return result

    def cancel(self) -> None:
        self.permit.clear()

    def close(self) -> None:
        self.cancel()
        if self.thread is not None:
            self.thread.join(timeout=1)


def close_provider(provider: Provider) -> None:
    close = getattr(provider, "close", None)
    if close is not None:
        close()


class Enforcement:
    def __init__(
        self,
        config: Config,
        provider: Provider,
        database: Storage,
        clock: Clock,
        dispatcher: Dispatcher | None,
        notifiers: list[Notifier],
        worker: Worker | None = None,
        can_dispatch: Callable[[], bool] = lambda: True,
    ) -> None:
        self.config = config
        self.provider = provider
        self.db = database
        self.clock = clock
        self.dispatcher = dispatcher
        self.notifiers = notifiers
        self.worker = worker or ActionWorker()
        self.can_dispatch = can_dispatch
        self.policy = EnforcePolicy(config.action.cancel_window)
        self.check = CheckResult(False, "initial_provider_check_pending")
        self.prepared_at: float | None = None
        self.hook_finished_at: float | None = None
        self.hook: Command | None = None
        self.period_id: int | None = None
        self.action_id: int | None = None
        self.notice_ids: tuple[int, ...] = ()
        self.notice_deadline: float | None = None
        self.quote: PriceQuote | None = None
        self.reset_required = False
        self.blocked_reason = "initial_provider_check_pending"
        self.worker.submit("initial", provider.check_credentials)

    @property
    def state(self) -> State:
        return self.policy.state

    def _notify(self, kind: str, detail: str) -> tuple[int, ...]:
        if self.dispatcher is None or self.period_id is None or self.quote is None:
            return ()
        rate = self.quote.hourly
        lead = "Price unknown" if rate is None else f"${usd(rate)}/h estimated"
        if kind == "stopping" and rate is not None:
            value = usd(dollars(self.config.savings_cap_hours * 3600, rate))
            lead = f"~${value} estimated capped savings"
        message = f"{lead} | idlestop {kind}: {self.provider.describe()}. {detail}"
        attempts = []
        for notifier in self.notifiers:
            attempt = self.db.claim_notification(
                self.period_id, notifier.name, self.clock.time(), self.config.notify.cooldown, kind
            )
            if attempt is not None:
                self.dispatcher.submit(attempt, notifier, message)
                attempts.append(attempt)
        return tuple(attempts)

    def _emit(self, event: Transition | None, quote: PriceQuote) -> None:
        if event is None:
            return
        if event.from_state == "ACTIVE" and event.to_state == "WARNING":
            # IDLE is instantaneous in enforce mode, but both specified edges
            # remain explicit in the audit and share one period/price snapshot.
            self.db.record_transition(
                replace(event, to_state="IDLE", reason="Observed idle qualification complete"),
                quote,
                self.config.action.cancel_window,
                self.config.savings_cap_hours,
            )
            event = replace(event, from_state="IDLE")
        self.db.record_transition(
            event,
            quote,
            self.config.action.cancel_window,
            self.config.savings_cap_hours,
            end_at=self.db.observed_idle_until(),
        )
        if event.to_state == "WARNING":
            new_intent = getattr(self.provider, "new_intent", None)
            if new_intent is not None:
                new_intent()
            idle = self.db.current_idle()
            assert idle is not None
            self.period_id = int(str(idle["id"]))
            self.quote = quote
            self.hook_finished_at = None
            self.prepared_at = None
            self.notice_ids = ()
            self.notice_deadline = None
            self._notify(
                "warning",
                f"GPU idle {event.idle_minutes:.1f} min. "
                f"Stopping in {self.config.action.cancel_window / 60:g} min. "
                "Run idlestop cancel or idlestop pause 2h to cancel. "
                "Any activity or unknown telemetry cancels the pending flow.",
            )
            # Start the full window after the local warning is durable and the
            # remote attempt is queued; audit latency cannot shorten it.
            self.policy.deadline = self.clock.monotonic() + self.config.action.cancel_window
        elif event.to_state == "ACTIVE":
            self.reset_required = True
            self.prepared_at = None
            self.hook_finished_at = None
            self.worker.cancel()
            if self.hook is not None:
                self.hook.cancel(self.clock.monotonic())
            if isinstance(self.provider, GenericProvider):
                self.provider.cancel()
            self._notify("error" if "hook failed" in event.reason else "cancelled", event.reason)
        elif event.to_state == "STOP_FAILED":
            self._notify("error", event.reason)
        elif event.to_state == "STOPPED":
            self._notify(
                "accepted", "Stop request accepted; shutdown and billing savings unconfirmed."
            )

    def tick(
        self,
        d: Detection,
        uuids: list[str],
        quote: PriceQuote,
        cancelled: bool,
        sampled_at: float | None = None,
    ) -> None:
        wall, now = self.clock.time(), self.clock.monotonic()
        observed = now if sampled_at is None else sampled_at
        fresh_for = min(self.config.detection.sample_interval, 1.0) * 1.5
        self.reset_required = False
        completion = self.worker.poll()
        if completion is not None and completion[0] == "initial":
            result = completion[1]
            self.check = (
                result if isinstance(result, CheckResult) else CheckResult(False, result.detail)
            )
            close_provider(self.provider)
            self.db.record_message(
                wall, self.state.value, f"Provider preflight: {self.check.detail}"
            )
            for warning in self.check.warnings:
                self.db.record_message(wall, self.state.value, warning)
            completion = None
        visible, inventory_reason = inventory_check(
            uuids, self.check.gpu_count, self.config.action.full_machine_gpu_uuids
        )
        fresh = 0 <= now - observed <= fresh_for
        allowed = self.check.success and visible and self.can_dispatch() and fresh
        cleanup_pending = self.state == State.ACTIVE and (
            self.worker.kind is not None or self.hook is not None
        )
        if cleanup_pending:
            allowed = False  # Old preflight/hook cleanup must finish before a new episode.
        self.blocked_reason = (
            "" if allowed else (inventory_reason if self.check.success else self.check.detail)
        )
        if not fresh:
            self.blocked_reason = "stale_observation"
        elif cleanup_pending:
            self.blocked_reason = "previous_effect_cleanup_pending"
        guarded = (
            d
            if allowed
            else replace(
                d,
                known=False,
                current_idle=False,
                qualified=False,
                reason=f"Enforcement blocked: {self.blocked_reason}",
            )
        )
        if self.state == State.STOP_FAILED:
            guarded = d  # Stay failed while actually idle; no new automatic attempt.
        self._emit(self.policy.observe(guarded, wall, now, cancelled), quote)
        if not allowed:
            self.reset_required = True

        if completion is not None:
            kind, result = completion
            if kind == "prepare":
                if self.state == State.STOPPING and isinstance(result, CheckResult):
                    self.check = result
                    valid, reason = inventory_check(
                        uuids, result.gpu_count, self.config.action.full_machine_gpu_uuids
                    )
                    if result.success and valid and guarded.current_idle and not cancelled:
                        self.prepared_at = now  # Require a later fresh sample before dispatch.
                    else:
                        self.policy.inflight = True
                        self._emit(
                            self.policy.stop_finished(
                                False,
                                False,
                                wall,
                                now,
                                d,
                                result.detail if not result.success else reason,
                            ),
                            quote,
                        )
                        close_provider(self.provider)
                else:
                    close_provider(self.provider)  # A stale preflight never releases an action.
            elif kind == "stop" and isinstance(result, StopResult):
                if self.action_id is not None:
                    self.db.finish_stop_action(self.action_id, wall, result.success, result.detail)
                    self.action_id = None
                if self.state == State.STOPPING:
                    self._emit(
                        self.policy.stop_finished(
                            result.success, result.retryable, wall, now, d, result.detail
                        ),
                        quote,
                    )
                elif result.success:
                    # Once dispatched, a cloud request cannot be recalled. Retain a
                    # late acceptance rather than claim the cancel undid the request.
                    previous = self.policy.state
                    self.policy.state = State.STOPPED
                    self._emit(
                        Transition(
                            wall,
                            previous.value,
                            "STOPPED",
                            "In-flight request accepted after cancellation; cannot recall dispatch",
                            d.idle_seconds / 60,
                            d.avg_util,
                            d.net_mbps,
                        ),
                        quote,
                    )
                self.prepared_at = None

        if self.hook is not None:
            result_hook = self.hook.poll(now)
            if result_hook is not None:
                self.db.record_message(wall, self.state.value, f"Safety hook: {result_hook.detail}")
                for stream, output in (
                    ("stdout", result_hook.stdout),
                    ("stderr", result_hook.stderr),
                ):
                    if output:
                        self.db.record_message(
                            wall, self.state.value, f"Hook {stream} (bounded/redacted): {output}"
                        )
                self.hook.close()
                self.hook = None
                if self.state == State.PRE_STOP_HOOK:
                    self._emit(
                        self.policy.hook_finished(
                            result_hook.success,
                            self.config.action.on_hook_failure == "continue",
                            wall,
                            d,
                        ),
                        quote,
                    )
                    self.hook_finished_at = now

        if self.state == State.PRE_STOP_HOOK and self.hook is None:
            command = self.config.action.pre_stop_hook
            if command:
                self.db.record_message(
                    wall, self.state.value, "Starting configured safety hook; command omitted"
                )
                references = [
                    self.config.providers.runpod.api_key_env,
                    self.config.providers.vast.api_key_env,
                ]
                references.extend(
                    value
                    for name, value in self.config.notify.model_dump().items()
                    if name.endswith("_env") and isinstance(value, str)
                )
                self.hook = Command(
                    command, now, self.config.action.pre_stop_hook_timeout, references
                )
            else:
                self._emit(self.policy.hook_finished(True, False, wall, d), quote)
                self.hook_finished_at = now

        if self.state != State.STOPPING or self.worker.kind is not None or not allowed:
            return
        if (
            self.hook_finished_at is None
            or now <= self.hook_finished_at
            or now < self.policy.retry_at
        ):
            return
        if self.prepared_at is None:
            self.worker.submit("prepare", self.provider.check_credentials)
            return
        if now <= self.prepared_at or not guarded.current_idle or cancelled:
            return
        if self.notice_deadline is None:
            self.notice_ids = self._notify(
                "stopping", "Preparing dispatch after warning/hook; shutdown unconfirmed."
            )
            self.notice_deadline = now + 10
        if self.notice_ids and not self.db.notifications_finished(self.notice_ids):
            if now < self.notice_deadline:
                return
            self.db.record_message(
                wall,
                self.state.value,
                "Stopping notification still pending after bounded wait; delivery is best-effort",
            )
        # A control can arrive while the GPU sample is being collected or a
        # preflight result is being processed. Drain controls once more here.
        controls = self.db.controls(self.clock.time(), self.clock.monotonic())
        if (
            controls.cancelled
            or self.clock.time() < controls.pause_until
            or not self.can_dispatch()
        ):
            self._emit(self.policy.observe(replace(d, current_idle=False), wall, now, True), quote)
            close_provider(self.provider)
            return
        if self.policy.begin_attempt(now):
            assert self.period_id is not None
            self.action_id = self.db.begin_stop_action(
                self.period_id,
                self.provider.name,
                self.provider.describe(),
                self.config.action.mode,
                wall,
            )
            self.db.record_message(
                wall,
                self.state.value,
                f"Dispatching {self.config.action.mode} attempt {self.policy.attempts}; "
                "fresh telemetry/controls checked",
            )
            final = self.db.controls(self.clock.time(), self.clock.monotonic())
            if (
                final.cancelled
                or self.clock.time() < final.pause_until
                or not self.can_dispatch()
                or not 0 <= self.clock.monotonic() - observed <= fresh_for
            ):
                self.db.finish_stop_action(
                    self.action_id, self.clock.time(), False, "cancelled_or_stale_before_dispatch"
                )
                self.action_id = None
                self._emit(
                    self.policy.observe(
                        replace(d, current_idle=False),
                        self.clock.time(),
                        self.clock.monotonic(),
                        True,
                    ),
                    quote,
                )
                close_provider(self.provider)
                return
            self.worker.submit("stop", self.provider.stop)

    def close(self) -> None:
        if self.hook is not None:
            self.hook.close()
        self.worker.cancel()
        if isinstance(self.provider, GenericProvider):
            self.provider.cancel()
        close_provider(self.provider)
        self.worker.close()
        completion = self.worker.poll()
        if self.action_id is not None:
            result = completion[1] if completion is not None else None
            self.db.finish_stop_action(
                self.action_id,
                self.clock.time(),
                isinstance(result, StopResult) and result.success,
                result.detail if result is not None else "shutdown_delivery_unknown",
            )
            self.action_id = None
