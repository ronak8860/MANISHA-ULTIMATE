from manisha.core.memory import MemoryStore


def test_relevant_context_recognizes_hindi_terms(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA योजना में task planning और सुरक्षा शामिल है", scope="global")

    context = store.relevant_context("योजना सुरक्षा")

    assert "task planning" in context


def test_relevant_context_ranks_exact_phrase_and_confidence(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add(
        "project",
        "MANISHA release workflow checklist",
        confidence=0.1,
        scope="global",
    )
    store.add(
        "project",
        "The MANISHA release workflow checklist is approved",
        confidence=0.95,
        scope="global",
    )

    context = store.relevant_context("MANISHA release workflow checklist")

    assert context.index("confidence 0.95") < context.index("confidence 0.10")


def test_relevant_context_does_not_match_short_noise_tokens(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("semantic", "MANISHA has a robust memory retrieval engine", scope="global")

    assert store.relevant_context("an of to") == ""
