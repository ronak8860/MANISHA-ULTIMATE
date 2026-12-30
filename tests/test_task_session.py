from manisha.core.task_session import TaskSession


def test_task_session_is_active_until_closed():
    session = TaskSession()
    assert session.is_active() is True
    session.close()
    assert session.is_active() is False


def test_emergency_stop_revokes_active_task_session():
    session = TaskSession()
    session.stop()
    assert session.is_active() is False


def test_closed_task_session_cannot_be_reactivated():
    session = TaskSession()
    session.close()
    assert session.is_active() is False


def test_late_cleanup_callback_failure_does_not_escape_stop_boundary():
    session = TaskSession()
    session.stop()
    calls = []

    def fail():
        raise RuntimeError("cleanup failed")

    session.add_stop_callback(fail)
    session.add_stop_callback(lambda: calls.append("completed"))
    assert calls == ["completed"]
    assert session.is_active() is False


def test_stop_callbacks_are_registered_or_run_immediately_after_stop():
    session = TaskSession()
    calls = []
    session.add_stop_callback(lambda: calls.append("before"))
    session.stop()
    session.add_stop_callback(lambda: calls.append("after"))
    assert calls == ["before", "after"]
    assert session.is_active() is False


def test_concurrent_stop_and_callback_registration_runs_each_callback_once():
    from threading import Barrier, Lock, Thread

    session = TaskSession()
    count_lock = Lock()
    counts = {index: 0 for index in range(20)}
    barrier = Barrier(21)

    def register(index):
        barrier.wait()
        def callback():
            with count_lock:
                counts[index] += 1
        session.add_stop_callback(callback)

    workers = [Thread(target=register, args=(index,)) for index in range(20)]
    for worker in workers:
        worker.start()
    stopper = Thread(target=lambda: (barrier.wait(), session.stop()))
    stopper.start()
    for worker in workers:
        worker.join()
    stopper.join()

    assert session.is_active() is False
    assert counts == {index: 1 for index in range(20)}


def test_task_session_records_stop_reason_and_waits_for_stop():
    session = TaskSession()
    assert session.wait_for_stop(timeout=0.001) is False
    session.stop("emergency_stop")
    assert session.wait_for_stop(timeout=0) is True
    assert session.stop_reason == "emergency_stop"

def test_task_session_raises_typed_cancellation_after_stop():
    import pytest
    from manisha.core.task_session import TaskCancelledError
    session = TaskSession()
    session.stop("user_cancelled")
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        session.raise_if_stopped()

def test_task_session_stop_reason_is_validated_and_first_stop_wins():
    import pytest
    session = TaskSession()
    with pytest.raises(ValueError, match="Stop reason"):
        session.stop("")
    session.stop("user_cancelled")
    session.stop("emergency_stop")
    assert session.stop_reason == "user_cancelled"
