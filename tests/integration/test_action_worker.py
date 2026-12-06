import threading

from idlestop.enforcement import ActionWorker
from idlestop.providers.base import CheckResult


def test_provider_worker_is_nonblocking_and_allows_only_one_operation():
    worker = ActionWorker()
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def slow_read():
        started.set()
        assert release.wait(2)
        finished.set()
        return CheckResult(True, "synthetic", 1)

    try:
        assert worker.submit("prepare", slow_read)
        assert started.wait(1)
        assert worker.poll() is None
        assert not worker.submit("stop", lambda: (_ for _ in ()).throw(AssertionError()))
        worker.cancel()  # A running read can complete; cancellation never releases an action.
        release.set()
        assert finished.wait(1)
        worker.close()
        kind, result = worker.poll()
        assert kind == "prepare" and result.success
    finally:
        release.set()
        worker.close()


def test_cancelled_queue_does_not_start_provider_action(monkeypatch):
    callbacks = []

    class DelayedThread:
        def __init__(self, target, **kwargs):
            callbacks.append(target)

        def start(self):
            pass

        def join(self, **kwargs):
            pass

    monkeypatch.setattr("idlestop.enforcement.threading.Thread", DelayedThread)
    worker = ActionWorker()
    calls = []
    worker.submit("stop", lambda: calls.append("must not run"))
    worker.cancel()
    callbacks[0]()
    assert not calls and worker.poll()[1].detail == "cancelled_before_dispatch"


def test_worker_never_exposes_raw_provider_exception(monkeypatch):
    callbacks = []

    class Thread:
        def __init__(self, target, **kwargs):
            callbacks.append(target)

        def start(self):
            callbacks[-1]()

    monkeypatch.setattr("idlestop.enforcement.threading.Thread", Thread)
    worker = ActionWorker()

    def fail():
        raise RuntimeError("synthetic credential reflection")

    worker.submit("prepare", fail)
    assert worker.poll()[1].detail == "provider_internal_error"
    worker.submit("stop", fail)
    assert worker.poll()[1].detail == "provider_internal_error_delivery_unknown"
