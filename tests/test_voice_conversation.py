from manisha.core.wake_word import WakeWordSession


def test_wake_session_accepts_commands_and_extends_conversation_window():
    session = WakeWordSession(active_seconds=12)

    assert session.process_transcript("manisha", now=100) is True
    assert session.is_awake(now=111) is True

    assert session.accept_command(now=111) is True
    assert session.is_awake(now=122) is True
    assert session.is_awake(now=124) is False


def test_command_does_not_extend_an_expired_session():
    session = WakeWordSession(active_seconds=12)

    assert session.process_transcript("manisha", now=100) is True
    assert session.accept_command(now=112) is False
    assert session.is_awake(now=112) is False


def test_command_does_not_extend_before_wake_word():
    session = WakeWordSession(active_seconds=12)

    assert session.accept_command(now=100) is False
    assert session.is_awake(now=100) is False
