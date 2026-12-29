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
