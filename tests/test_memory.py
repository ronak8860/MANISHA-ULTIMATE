import json
from datetime import datetime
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
    assert "\n" in context
    assert "private-project" not in context
    assert "Unrelated warehouse stock note" not in context


def test_relevant_context_is_bounded_and_empty_for_unrelated_query(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA " + ("important context " * 100), scope="global")
    assert len(store.relevant_context("MANISHA important context", max_chars=256)) <= 256
    assert store.relevant_context("zebra quantum telescope") == ""


def test_relevant_context_finds_old_matching_memory_beyond_recent_500(tmp_path):
    import sqlite3

    database = tmp_path / "memory.sqlite3"
    store = MemoryStore(database)
    store.add("project", "MANISHA legacy release migration checklist", scope="global")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            """INSERT INTO memories
               (category,content,source,confidence,scope,created_at,expires_at)
               VALUES(?,?,?,?,?,?,NULL)""",
            [("working", f"unrelated temporary note {index}", "user", 1.0,
              "global", "2026-01-01T00:00:00+00:00") for index in range(501)],
        )

    context = store.relevant_context("MANISHA legacy release migration")

    assert "legacy release migration checklist" in context


def test_memory_rejects_api_keys_and_authorization_headers(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    for value in ("api_key=plain-secret-value", "Authorization: Bearer abc.def.ghi"):
        with pytest.raises(MemoryValidationError):
            store.add("semantic", value)


def test_relevant_context_includes_memory_provenance(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("project", "MANISHA mission runner architecture",
                     source="user correction", confidence=0.85, scope="global")
    context = store.relevant_context("MANISHA mission runner architecture")
    assert "user correction" in context
    assert "0.85" in context
    assert item["created_at"][:10] in context


@pytest.mark.parametrize("query, expected", [
    ("100% ready", ["The shipment is 100% ready"]),
    ("file_name", ["Use file_name for the export"]),
    (r"C:\\temp", [r"Store output under C:\\temp"]),
])
def test_search_treats_sql_like_metacharacters_as_literal_text(tmp_path, query, expected):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("semantic", "The shipment is 100% ready")
    store.add("semantic", "Use file_name for the export")
    store.add("semantic", r"Store output under C:\\temp")
    store.add("semantic", "Unrelated ordinary note")

    assert [item["content"] for item in store.search(query)] == expected


def test_search_rejects_queries_over_the_memory_content_limit(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.search("x" * 4001)

@pytest.mark.parametrize("query", ["x" * 4001, None, 123])
def test_relevant_context_rejects_invalid_or_oversized_queries(tmp_path, query):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.relevant_context(query)



@pytest.mark.parametrize("secret", [
    "AWS key AKIAIOSFODNN7EXAMPLE",
    "Google key " + "AIza" + "A" * 35,
    "Stripe live key sk_live_1234567890abcdefghijklmnop",
    "Stripe restricted key rk_test_1234567890abcdefghijklmnop",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n-----END RSA PRIVATE KEY-----",
    "-----BEGIN OPENSSH PRIVATE KEY-----\nkey-material\n-----END OPENSSH PRIVATE KEY-----",
])
def test_refuses_additional_provider_secrets(tmp_path, secret):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.add("semantic", secret)


@pytest.mark.parametrize("confidence", [
    float("nan"), float("inf"), float("-inf"), True, False, -0.01, 1.01
])
def test_memory_confidence_must_be_finite_and_in_range(tmp_path, confidence):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError, match="Confidence"):
        store.add("semantic", "A harmless fact", confidence=confidence)


@pytest.mark.parametrize("method", ["list", "search"])
@pytest.mark.parametrize("include_expired", ["false", 0, 1, None])
def test_expiry_visibility_flag_requires_an_explicit_boolean(tmp_path, method, include_expired):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError, match="boolean"):
        if method == "list":
            store.list(include_expired=include_expired)
        else:
            store.search("memory", include_expired=include_expired)


def test_update_rejects_non_finite_confidence_without_changing_record(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("semantic", "Keep this fact", confidence=0.75)

    with pytest.raises(MemoryValidationError, match="Confidence"):
        store.update(item["id"], confidence=float("nan"))

    saved = store.list()[0]
    assert saved["content"] == "Keep this fact"
    assert saved["confidence"] == pytest.approx(0.75)


def test_relevant_context_prefers_recent_memory_when_relevance_is_equal(tmp_path):
    from datetime import datetime, timedelta, timezone

    database = tmp_path / "memory.sqlite3"
    store = MemoryStore(database)
    fresh = store.add("semantic", "MANISHA mission recovery policy", scope="global")
    old = store.add("semantic", "MANISHA mission recovery policy", scope="global")
    import sqlite3
    now = datetime(2027, 1, 10, tzinfo=timezone.utc)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE memories SET created_at=? WHERE id=?",
            ((now - timedelta(days=400)).isoformat(), old["id"]),
        )
        connection.execute(
            "UPDATE memories SET created_at=? WHERE id=?",
            ((now - timedelta(days=2)).isoformat(), fresh["id"]),
        )

    context = store.relevant_context("MANISHA mission recovery", now=now)

    assert context.index("saved 2027-01-08") < context.index("saved 2025-12-06")


def test_relevant_context_accepts_timezone_aware_reference_time(tmp_path):
    from datetime import datetime, timezone

    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA recovery workflow", scope="global")
    context = store.relevant_context(
        "MANISHA recovery",
        now=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )
    assert "MANISHA recovery workflow" in context


@pytest.mark.parametrize("now", ["2027-01-01T00:00:00", "bad-time", 123, True])
def test_relevant_context_rejects_invalid_reference_time(tmp_path, now):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError, match="timezone-aware"):
        store.relevant_context("MANISHA recovery", now=now)


def test_relevant_context_freshness_does_not_override_stronger_relevance(tmp_path):
    from datetime import datetime, timedelta, timezone
    import sqlite3

    database = tmp_path / "memory.sqlite3"
    store = MemoryStore(database)
    weaker = store.add("semantic", "MANISHA recovery", confidence=0.1, scope="global")
    stronger = store.add("semantic", "MANISHA recovery MANISHA recovery", confidence=1.0, scope="global")
    now = datetime(2027, 1, 10, tzinfo=timezone.utc)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE memories SET created_at=? WHERE id=?",
            ((now - timedelta(days=1)).isoformat(), weaker["id"]),
        )
        connection.execute(
            "UPDATE memories SET created_at=? WHERE id=?",
            ((now - timedelta(days=500)).isoformat(), stronger["id"]),
        )

    context = store.relevant_context("MANISHA recovery", now=now)
    assert context.index("MANISHA recovery MANISHA recovery") < context.index("MANISHA recovery]")


def test_relevant_context_uses_reference_time_for_expiry_visibility(tmp_path):
    from datetime import datetime, timedelta, timezone

    store = MemoryStore(tmp_path / "memory.sqlite3")
    now = datetime(2027, 1, 10, tzinfo=timezone.utc)
    store.add(
        "project", "MANISHA recovery checklist",
        expires_at=(now + timedelta(days=1)).isoformat(),
    )
    assert "MANISHA recovery checklist" in store.relevant_context(
        "MANISHA recovery", now=now,
    )
    assert store.relevant_context(
        "MANISHA recovery", now=now + timedelta(days=2),
    ) == ""



def test_relevant_context_suppresses_exact_duplicate_memories(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("semantic", "MANISHA mission recovery checklist", source="older")
    store.add("project", "MANISHA mission recovery checklist", source="newer")

    context = store.relevant_context("MANISHA mission recovery")

    assert context.count("MANISHA mission recovery checklist") == 1


def test_relevant_context_duplicate_suppression_ignores_case_and_whitespace(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("semantic", "MANISHA   mission recovery checklist", confidence=0.7)
    store.add("semantic", "manisha mission recovery CHECKLIST", confidence=0.95)

    context = store.relevant_context("MANISHA mission recovery")

    assert context.count("mission recovery") == 1
    assert "confidence 0.95" in context


def test_relevant_context_keeps_distinct_memories_with_shared_terms(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA mission recovery checklist")
    store.add("project", "MANISHA mission scheduling checklist")

    context = store.relevant_context("MANISHA mission checklist")

    assert "recovery checklist" in context
    assert "scheduling checklist" in context


def test_relevant_context_applies_limit_after_duplicate_suppression(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("semantic", "MANISHA mission recovery checklist", confidence=0.7)
    store.add("semantic", "MANISHA mission recovery checklist", confidence=0.9)
    store.add("project", "MANISHA mission scheduling checklist")

    context = store.relevant_context("MANISHA mission checklist", limit=2)

    assert context.count("MANISHA mission recovery checklist") == 1
    assert context.count("MANISHA mission scheduling checklist") == 1



def test_relevant_context_can_be_filtered_to_selected_memory_categories(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA release workflow project detail")
    store.add("preference", "MANISHA release workflow concise preference")
    store.add("semantic", "MANISHA release workflow architecture fact")

    context = store.relevant_context(
        "MANISHA release workflow", categories=["project", "semantic"],
    )

    assert "project detail" in context
    assert "architecture fact" in context
    assert "concise preference" not in context


def test_relevant_context_empty_category_filter_returns_empty_context(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA release workflow project detail")
    assert store.relevant_context(
        "MANISHA release workflow", categories=[],
    ) == ""


@pytest.mark.parametrize("categories", [
    "project", ["unknown"], ["project", 1], [None], True, 123,
])
def test_relevant_context_rejects_invalid_category_filters(tmp_path, categories):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError, match="category"):
        store.relevant_context("MANISHA release workflow", categories=categories)


def test_relevant_context_category_filter_does_not_change_saved_memories(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA release workflow project detail")
    store.add("preference", "MANISHA release workflow preference detail")

    store.relevant_context("MANISHA release workflow", categories=["project"])

    assert len(store.list()) == 2


def test_delete_many_removes_only_explicit_ids_atomically(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    first = store.add("project", "First project note", scope="manisha")
    second = store.add("working", "Temporary note", scope="manisha")
    untouched = store.add("semantic", "Keep this note", scope="global")

    assert store.delete_many([first["id"], second["id"]]) == [first["id"], second["id"]]
    assert [item["id"] for item in store.list(include_expired=True)] == [untouched["id"]]


def test_delete_many_can_be_restricted_to_a_scope(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    private = store.add("project", "Private note", scope="private")
    global_item = store.add("project", "Global note", scope="global")

    assert store.delete_many([private["id"], global_item["id"]], scope="private") == [private["id"]]
    assert [item["id"] for item in store.list(include_expired=True)] == [global_item["id"]]


def test_delete_many_rejects_missing_ids_without_partial_deletion(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    first = store.add("project", "First note")
    with pytest.raises(MemoryValidationError, match="not found"):
        store.delete_many([first["id"], 9999])
    assert len(store.list(include_expired=True)) == 1


@pytest.mark.parametrize("ids", [[], None, "1", [True], [0], [-1], [1.5], [1, 1], list(range(1, 102))])
def test_delete_many_rejects_invalid_id_collections(tmp_path, ids):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.delete_many(ids)


@pytest.mark.parametrize("scope", ["", "   ", None, 42])
def test_delete_many_rejects_invalid_scope_filter(tmp_path, scope):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.delete_many([1], scope=scope)


def test_delete_many_returns_empty_for_valid_scope_with_no_matching_records(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("project", "Global note", scope="global")
    assert store.delete_many([item["id"]], scope="manisha") == []
    assert store.list(include_expired=True)[0]["id"] == item["id"]


def test_get_summary_reports_category_scope_and_expiry_counts(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "Active MANISHA note", scope="manisha")
    store.add("preference", "Global preference", scope="global")
    store.add("working", "Expired note", scope="manisha",
              expires_at="2020-01-01T00:00:00+00:00")

    summary = store.get_summary(now="2021-01-01T00:00:00+00:00")

    assert summary["total"] == 3
    assert summary["active"] == 2
    assert summary["expired"] == 1
    assert summary["by_category"] == {"preference": 1, "project": 1, "working": 1}
    assert summary["by_scope"] == {"global": 1, "manisha": 2}


def test_get_summary_scope_filter_isolated_and_bounded(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("project", "MANISHA note", scope="manisha")
    store.add("project", "Other note", scope="other")

    assert store.get_summary(scope="manisha")["total"] == 1


@pytest.mark.parametrize("now", ["not-a-date", datetime(2026, 1, 1), True, 123])
def test_get_summary_rejects_invalid_reference_time(tmp_path, now):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.get_summary(now=now)


def test_get_summary_rejects_invalid_scope(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(MemoryValidationError):
        store.get_summary(scope="   ")
