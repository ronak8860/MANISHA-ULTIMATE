import time

from manisha.core.wake_word import WakeWordSession, contains_wake_word


def test_detects_manisha_as_a_standalone_word_case_insensitively():
    assert contains_wake_word("MANISHA, open Excel")
    assert contains_wake_word("hey Manisha")
    assert contains_wake_word("manisha")


def test_does_not_match_name_inside_another_word():
    assert not contains_wake_word("manishasomething")
    assert not contains_wake_word("humanisha")


def test_wake_session_only_triggers_when_asleep():
    session = WakeWordSession(wake_word="manisha", active_seconds=5)
    assert session.process_transcript("Manisha, hello", now=10) is True
    assert session.process_transcript("Manisha again", now=11) is False
    assert session.is_awake(now=14)
    assert session.is_awake(now=16) is False
    assert session.process_transcript("MANISHA", now=17) is True


def test_custom_wake_word_is_normalized():
    session = WakeWordSession(wake_word="Hey MANISHA")
    assert session.process_transcript("hey manisha", now=1) is True
