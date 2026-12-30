import json
import pytest

from manisha.core.memory import MemoryStore, MemoryValidationError


def test_add_and_list_memory_with_provenance(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add(
        category="preference",
        content="Prefer concise Hindi explanations.",
        source="user",
        confidence=0.95,
        scope="global",
    )

    records = store.list(category="preference", scope="global")

    assert len(records) == 1
    assert records[0]["id"] == item["id"]
    assert records[0]["content"] == "Prefer concise Hindi explanations."
    assert records[0]["source"] == "user"
    assert records[0]["confidence"] == pytest.approx(0.95)
    assert records[0]["scope"] == "global"
    assert records[0]["created_at"]


def test_search_is_case_insensitive_and_scoped(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA uses a lightweight Windows app", scope="manisha")
    store.add("project", "Other project notes", scope="other")

    results = store.search("LIGHTWEIGHT", scope="manisha")

    assert [item["scope"] for item in results] == ["manisha"]


def test_rejects_invalid_category_and_confidence(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.add("unknown", "Some note")
    with pytest.raises(MemoryValidationError):
        store.add("semantic", "Some note", confidence=1.5)


@pytest.mark.parametrize("secret", [
    "my password=SuperSecret123",
    "API key: sk-abcdefghijklmnopqrstuvwxyz123456",
    "token ghp_abcdefghijklmnopqrstuvwxyz1234567890",
    "OTP is 123456",
])
def test_refuses_secrets_and_one_time_codes(tmp_path, secret):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.add("semantic", secret)


def test_delete_and_json_export(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("project", "Warehouse reconciliation notes", source="user")
    exported = json.loads(store.export_json())

    assert exported[0]["id"] == item["id"]
    assert store.delete(item["id"]) is True
    assert store.list() == []
    assert store.delete(item["id"]) is False



def test_update_corrects_memory_without_losing_provenance(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("preference", "Old preference", source="user", confidence=0.8)

    updated = store.update(
        item["id"], content="Corrected preference", confidence=0.99
    )

    assert updated["content"] == "Corrected preference"
    assert updated["confidence"] == pytest.approx(0.99)
    assert updated["source"] == "user"
    assert updated["category"] == "preference"


def test_update_rejects_secrets_and_unknown_memory_ids(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("semantic", "Safe fact")

    with pytest.raises(MemoryValidationError):
        store.update(item["id"], content="password=do-not-store")
    assert store.update(9999, content="No record") is None


def test_expired_memories_are_hidden_and_can_be_purged(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add(
        "working", "Temporary task context",
        expires_at="2020-01-01T00:00:00+00:00",
    )
    store.add("semantic", "Long-lived fact")

    assert [item["content"] for item in store.list()] == ["Long-lived fact"]
    assert store.purge_expired(now="2021-01-01T00:00:00+00:00") == 1
    assert len(store.list(include_expired=True)) == 1


def test_memory_list_limit_is_bounded_and_export_can_be_scoped(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA note", scope="manisha")
    store.add("project", "Other note", scope="other")

    assert len(store.list(limit=1)) == 1
    exported = json.loads(store.export_json(scope="manisha"))
    assert [item["content"] for item in exported] == ["MANISHA note"]

    with pytest.raises(MemoryValidationError):
        store.list(limit=501)


def test_relevant_context_returns_ranked_global_memories_and_excludes_other_scopes(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA Windows installer release workflow", scope="global")
    store.add("project", "MANISHA installer release checklist", scope="global")
    store.add("preference", "Prefer concise Hindi answers", scope="global")
    store.add("project", "MANISHA secret project note", scope="private-project")
    store.add("semantic", "Unrelated warehouse stock note", scope="global")

    context = store.relevant_context("MANISHA installer release")

    assert "Windows installer release workflow" in context
    assert "\\n" in context
    assert "private-project" not in context
    assert "Unrelated warehouse stock note" not in context


def test_relevant_context_is_bounded_and_empty_for_unrelated_query(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA " + ("important context " * 100), scope="global")
    assert len(store.relevant_context("MANISHA important context", max_chars=256)) <= 256
    assert store.relevant_context("zebra quantum telescope") == ""
