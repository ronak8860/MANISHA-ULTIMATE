from manisha.core.wake_word import remove_wake_word


def test_extracts_command_after_wake_word():
    assert remove_wake_word("MANISHA, open Excel") == "open Excel"


def test_wake_word_alone_has_no_command():
    assert remove_wake_word("Hey MANISHA!") == ""


def test_does_not_remove_name_inside_another_word():
    assert remove_wake_word("humanisha open Excel") == "humanisha open Excel"


def test_supports_multiword_wake_phrase():
    assert remove_wake_word("Hey MANISHA, open Excel", "hey manisha") == "open Excel"
