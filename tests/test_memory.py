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
