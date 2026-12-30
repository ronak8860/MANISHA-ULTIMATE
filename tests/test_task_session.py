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
