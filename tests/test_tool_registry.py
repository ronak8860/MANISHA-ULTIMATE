import pytest

from manisha.core.tool_registry import (
    ToolNotFoundError, ToolRegistry, ToolValidationError,
)


def registry_with_read_tool(handler=None):
    registry = ToolRegistry()
    registry.register(
        name="inventory.lookup",
        description="Read inventory by SKU",
        input_schema={
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=handler or (lambda payload: {"sku": payload["sku"], "qty": 12}),
    )
    return registry


def test_registered_tool_returns_structured_success():
    result = registry_with_read_tool().call("inventory.lookup", {"sku": "ABC"}, autonomy_level=1)
    assert result == {"status": "success", "result": {"sku": "ABC", "qty": 12}}


def test_rejects_missing_required_input_before_handler():
    called = []
    registry = registry_with_read_tool(lambda payload: called.append(payload))
    with pytest.raises(ToolValidationError, match="sku"):
        registry.call("inventory.lookup", {})
    assert called == []


def test_rejects_unknown_input_fields():
    with pytest.raises(ToolValidationError, match="(?i)unexpected"):
        registry_with_read_tool().call("inventory.lookup", {"sku": "ABC", "password": "x"})


def test_permission_gate_prevents_handler_execution():
    called = []
    registry = registry_with_read_tool(lambda payload: called.append(payload))
    result = registry.call("inventory.lookup", {"sku": "ABC"}, autonomy_level=0)
    assert result["status"] == "denied"
    assert called == []


def test_external_write_returns_approval_required_without_execution():
    called = []
    registry = ToolRegistry()
    registry.register(
        name="orders.cancel",
        description="Cancel an order",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "write", "scope": "external", "consequential": True},
        handler=lambda payload: called.append(payload),
    )
    result = registry.call("orders.cancel", {}, autonomy_level=3, approved=False)
    assert result["status"] == "approval_required"
    assert called == []


def test_duplicate_tool_names_are_rejected():
    registry = registry_with_read_tool()
    with pytest.raises(ValueError, match="already registered"):
        registry.register(
            name="inventory.lookup", description="duplicate",
            input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )


def test_unknown_tool_is_reported():
    with pytest.raises(ToolNotFoundError):
        ToolRegistry().call("missing.tool", {})


def test_describe_returns_detached_metadata():
    registry = registry_with_read_tool()
    metadata = registry.describe()
    metadata[0]["input_schema"]["properties"]["sku"]["type"] = "integer"
    metadata[0]["action"]["kind"] = "write"
    result = registry.call("inventory.lookup", {"sku": "SKU-1"}, autonomy_level=1)
    assert result["status"] == "success"


def test_full_control_mode_allows_reversible_local_tool_without_repeat_approval():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="files.rename",
        description="Rename a local file",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=lambda payload: called.append(True) or "renamed",
    )
    result = registry.call(
        "files.rename", {}, full_control_enabled=True, task_active=True
    )
    assert result == {"status": "success", "result": "renamed"}
    assert called == [True]


def test_full_control_mode_requires_an_active_task_and_disabled_mode_uses_legacy_permissions():
    registry = registry_with_read_tool()
    disabled_at_zero_autonomy = registry.call(
        "inventory.lookup", {"sku": "ABC"}, autonomy_level=0,
        full_control_enabled=False, task_active=True,
    )
    inactive = registry.call(
        "inventory.lookup", {"sku": "ABC"}, full_control_enabled=True, task_active=False
    )
    assert disabled_at_zero_autonomy["status"] == "denied"
    assert inactive["status"] == "denied"


def test_full_control_mode_never_runs_payment_or_password_tools():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="payments.submit",
        description="Submit a payment",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "payment", "scope": "external"},
        handler=lambda payload: called.append(True),
    )
    result = registry.call(
        "payments.submit", {}, full_control_enabled=True, task_active=True, approved=True
    )
    assert result["status"] == "denied"
    assert called == []


def test_full_control_allows_external_non_payment_action_without_repeat_approval():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="messages.send",
        description="Send a user-requested message",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "external_send", "scope": "external"},
        handler=lambda payload: called.append(True) or "sent",
    )
    result = registry.call(
        "messages.send", {}, full_control_enabled=True, task_active=True
    )
    assert result == {"status": "success", "result": "sent"}
    assert called == [True]



@pytest.mark.parametrize("tool_name,action,properties", [
    ("payments.submit", {"kind": "write", "scope": "external"}, {}),
    ("purchases.create", {"kind": "write", "scope": "external"}, {}),
    ("credentials.store", {"kind": "write", "scope": "local", "reversible": True}, {}),
    ("profile.update", {"kind": "write", "scope": "local", "reversible": True},
     {"password": {"type": "string"}}),
    ("auth.configure", {"kind": "write", "scope": "external"},
     {"api_key": {"type": "string"}}),
    ("profile.update", {"kind": "write", "scope": "local", "reversible": True},
     {"passphrase": {"type": "string"}}),
])
def test_payment_and_credential_tools_are_blocked_even_if_misclassified(tool_name, action, properties):
    registry = ToolRegistry()
    called = []
    registry.register(
        name=tool_name,
        description="Sensitive operation incorrectly labelled as an ordinary write",
        input_schema={
            "type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False,
        },
        action=action,
        handler=lambda payload: called.append(True),
    )
    payload = {name: "not-a-real-secret" for name in properties}
    result = registry.call(
        tool_name, payload, full_control_enabled=True, task_active=True
    )
    assert result["status"] == "denied"
    assert called == []


def test_rust_policy_mirror_can_only_add_a_protected_action_denial(monkeypatch):
    import manisha.core.tool_registry as registry_module

    registry = ToolRegistry()
    called = []
    registry.register(
        name="profile.change_setting",
        description="Change an ordinary setting",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=lambda payload: called.append(True) or "changed",
    )
    monkeypatch.setattr(registry_module, "classify_protected_action", lambda name: True)
    result = registry.call("profile.change_setting", {}, full_control_enabled=True, task_active=True)
    assert result["status"] == "denied"
    assert called == []


def test_rust_negative_result_never_overrides_python_payment_protection(monkeypatch):
    import manisha.core.tool_registry as registry_module

    registry = ToolRegistry()
    called = []
    registry.register(
        name="payments.submit",
        description="Submit a payment",
        input_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        action={"kind": "write", "scope": "external"},
        handler=lambda payload: called.append(True),
    )
    monkeypatch.setattr(registry_module, "classify_protected_action", lambda name: False)
    result = registry.call("payments.submit", {}, full_control_enabled=True, task_active=True)
    assert result["status"] == "denied"
    assert called == []


def test_tool_registry_rejects_unreviewed_action_kinds_at_registration():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="unknown"):
        registry.register(
            name="system.future_action", description="Unreviewed action",
            input_schema={"type": "object", "properties": {}, "required": [],
                          "additionalProperties": False},
            action={"kind": "future_tool_action", "scope": "local"},
            handler=lambda payload: "should never run",
        )


def test_nested_credential_fields_are_denied_even_inside_generic_objects():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="records.update", description="Update a record",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=lambda payload: called.append(payload),
    )
    result = registry.call(
        "records.update", {"metadata": {"provider": {"apiKey": "secret-value"}}},
        full_control_enabled=True, task_active=True,
    )
    assert result["status"] == "denied"
    assert called == []


def test_camel_case_sensitive_schema_fields_are_denied():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="profile.update", description="Update profile",
        input_schema={"type": "object", "properties": {"accessToken": {"type": "string"}},
                      "required": ["accessToken"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=lambda payload: called.append(payload),
    )
    result = registry.call(
        "profile.update", {"accessToken": "sensitive"},
        full_control_enabled=True, task_active=True,
    )
    assert result["status"] == "denied"
    assert called == []


def test_money_transfer_tool_names_are_denied_even_when_misclassified():
    registry = ToolRegistry()
    called = []
    registry.register(
        name="bank_transfer.create", description="Create a transfer",
        input_schema={"type": "object", "properties": {}, "required": [],
                      "additionalProperties": False},
        action={"kind": "write", "scope": "external"},
        handler=lambda payload: called.append(payload),
    )
    result = registry.call(
        "bank_transfer.create", {}, full_control_enabled=True, task_active=True,
    )
    assert result["status"] == "denied"
    assert called == []


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_rejects_non_finite_numbers_inside_number_fields(value):
    registry = ToolRegistry()
    registry.register(
        name="metrics.record", description="Record a metric",
        input_schema={"type": "object", "properties": {"value": {"type": "number"}},
                      "required": ["value"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    with pytest.raises(ToolValidationError, match="finite"):
        registry.call("metrics.record", {"value": value})


@pytest.mark.parametrize("payload", [
    {"sku": "x" * 50001},
    {"sku": {"nested": {"value": "ok"}}},
])
def test_rejects_oversized_or_wrongly_typed_tool_inputs(payload):
    with pytest.raises(ToolValidationError):
        registry_with_read_tool().call("inventory.lookup", payload)


def test_rejects_payload_exceeding_total_json_byte_limit():
    registry = ToolRegistry()
    registry.register(
        name="records.inspect", description="Inspect bounded metadata",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    with pytest.raises(ToolValidationError, match="size"):
        registry.call("records.inspect", {"metadata": {f"part{i}": "x" * 50000 for i in range(6)}})


def test_rejects_excessively_deep_nested_payload():
    registry = ToolRegistry()
    registry.register(
        name="records.inspect", description="Inspect nested metadata",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    nested = {"leaf": "ok"}
    for _ in range(12):
        nested = {"child": nested}
    with pytest.raises(ToolValidationError, match="depth"):
        registry.call("records.inspect", {"metadata": nested})


def test_rejects_non_json_nested_values_and_non_string_keys():
    registry = ToolRegistry()
    registry.register(
        name="records.inspect", description="Inspect metadata",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    with pytest.raises(ToolValidationError):
        registry.call("records.inspect", {"metadata": {"bad": object()}})
    with pytest.raises(ToolValidationError):
        registry.call("records.inspect", {"metadata": {1: "bad"}})


def test_handler_receives_detached_nested_payload():
    original = {"metadata": {"tags": ["original"]}}
    registry = ToolRegistry()
    registry.register(
        name="records.mutate_copy", description="Mutate a detached copy",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: payload["metadata"]["tags"].append("changed") or "ok",
    )
    result = registry.call("records.mutate_copy", original)
    assert result["status"] == "success"
    assert original == {"metadata": {"tags": ["original"]}}


@pytest.mark.parametrize("enum", ["not-a-list", [1, 1], [True, 1], ["x"] * 101])
def test_rejects_invalid_or_ambiguous_schema_enums(enum):
    registry = ToolRegistry()
    with pytest.raises(ValueError):
        registry.register(
            name="records.enum_check", description="Enum validation",
            input_schema={"type": "object", "properties": {"mode": {"type": "integer", "enum": enum}},
                          "required": ["mode"], "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )


def test_rejects_oversized_or_duplicate_schema_fields():
    registry = ToolRegistry()
    properties = {f"field_{index}": {"type": "string"} for index in range(65)}
    with pytest.raises(ValueError, match="bounded"):
        registry.register(
            name="records.too_many", description="Too many fields",
            input_schema={"type": "object", "properties": properties, "required": [],
                          "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )
    with pytest.raises(ValueError, match="duplicate"):
        registry.register(
            name="records.duplicate_required", description="Duplicate required field",
            input_schema={"type": "object", "properties": {"sku": {"type": "string"}},
                          "required": ["sku", "sku"], "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )


def test_rejects_unreviewed_action_metadata_fields():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="metadata"):
        registry.register(
            name="records.bad_policy", description="Unknown action metadata",
            input_schema={"type": "object", "properties": {}, "required": [],
                          "additionalProperties": False},
            action={"kind": "read", "scope": "local", "bypass": True},
            handler=lambda payload: None,
        )


def test_enum_type_matching_does_not_treat_boolean_as_integer():
    registry = ToolRegistry()
    registry.register(
        name="records.mode", description="Select integer mode",
        input_schema={"type": "object", "properties": {"mode": {"type": "integer", "enum": [1]}},
                      "required": ["mode"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    with pytest.raises(ToolValidationError):
        registry.call("records.mode", {"mode": True})


def test_schema_rejects_unhashable_property_types_and_action_kinds():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="supported type"):
        registry.register(
            name="records.bad_type", description="Bad property type",
            input_schema={"type": "object", "properties": {"data": {"type": ["object"]}},
                          "required": [], "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )
    with pytest.raises(ValueError, match="action kind"):
        registry.register(
            name="records.bad_action", description="Bad action kind",
            input_schema={"type": "object", "properties": {}, "required": [],
                          "additionalProperties": False},
            action={"kind": ["read"], "scope": "local"}, handler=lambda payload: None,
        )


def test_number_schema_accepts_large_finite_python_integers_without_overflow():
    registry = ToolRegistry()
    registry.register(
        name="metrics.record", description="Record a metric",
        input_schema={"type": "object", "properties": {"value": {"type": "number"}},
                      "required": ["value"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "ok",
    )
    with pytest.raises(ToolValidationError, match="range"):
        registry.call("metrics.record", {"value": 1 << 300})


def test_rejects_nested_objects_with_too_many_fields_and_arrays_with_too_many_items():
    registry = ToolRegistry()
    registry.register(
        name="records.inspect", description="Inspect bounded metadata",
        input_schema={"type": "object", "properties": {
            "metadata": {"type": "object"}, "items": {"type": "array"}},
            "required": [], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    with pytest.raises(ToolValidationError, match="too many fields"):
        registry.call("records.inspect", {"metadata": {f"k{i}": i for i in range(129)}})
    with pytest.raises(ToolValidationError, match="too many items"):
        registry.call("records.inspect", {"items": list(range(257))})


def test_rejects_payload_with_too_many_total_nodes():
    registry = ToolRegistry()
    registry.register(
        name="records.inspect", description="Inspect nested metadata",
        input_schema={"type": "object", "properties": {"metadata": {"type": "object"}},
                      "required": ["metadata"], "additionalProperties": False},
        action={"kind": "read", "scope": "local"}, handler=lambda payload: "called",
    )
    metadata = {f"k{i}": list(range(256)) for i in range(17)}
    payload = {"metadata": metadata}
    with pytest.raises(ToolValidationError, match="too many values"):
        registry.call("records.inspect", payload)


def test_schema_rejects_unhashable_required_names_cleanly():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="text names"):
        registry.register(
            name="records.bad_required", description="Invalid required names",
            input_schema={"type": "object", "properties": {}, "required": [[]],
                          "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )


def test_action_scope_must_be_a_string_and_unknown_metadata_is_not_accepted():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="scope"):
        registry.register(
            name="records.bad_scope", description="Invalid action scope",
            input_schema={"type": "object", "properties": {}, "required": [],
                          "additionalProperties": False},
            action={"kind": "read", "scope": ["local"]}, handler=lambda payload: None,
        )


def test_schema_rejects_non_finite_numeric_enum_values():
    registry = ToolRegistry()
    with pytest.raises(ValueError, match="invalid value"):
        registry.register(
            name="metrics.enum", description="Non-finite enum",
            input_schema={"type": "object", "properties": {
                "value": {"type": "number", "enum": [float("nan")]}},
                "required": [], "additionalProperties": False},
            action={"kind": "read", "scope": "local"}, handler=lambda payload: None,
        )


def test_rejects_non_text_top_level_payload_keys_cleanly():
    registry = registry_with_read_tool()
    with pytest.raises(ToolValidationError, match="field names"):
        registry.call("inventory.lookup", {1: "ABC"})


def test_schema_numeric_string_and_array_constraints_are_enforced():
    registry = ToolRegistry()
    registry.register(
        name="reports.validate",
        description="Validate bounded report inputs",
        input_schema={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                "label": {"type": "string", "maxLength": 8},
                "columns": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["limit", "label", "columns"],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: payload,
    )
    valid = registry.call(
        "reports.validate",
        {"limit": 5, "label": "Orders", "columns": ["SKU", "Qty"]},
        autonomy_level=1,
    )
    assert valid["status"] == "success"
    with pytest.raises(ToolValidationError, match="at least"):
        registry.call(
            "reports.validate",
            {"limit": 0, "label": "Orders", "columns": ["SKU"]},
            autonomy_level=1,
        )
    with pytest.raises(ToolValidationError, match="maximum length"):
        registry.call(
            "reports.validate",
            {"limit": 5, "label": "Too-long-label", "columns": ["SKU"]},
            autonomy_level=1,
        )
    with pytest.raises(ToolValidationError, match="Every item"):
        registry.call(
            "reports.validate",
            {"limit": 5, "label": "Orders", "columns": ["SKU", 7]},
            autonomy_level=1,
        )


def test_handler_validation_exceptions_are_not_converted_to_generic_errors():
    registry = registry_with_read_tool(
        lambda payload: (_ for _ in ()).throw(ValueError("unsafe path rejected"))
    )
    with pytest.raises(ValueError, match="unsafe path"):
        registry.call("inventory.lookup", {"sku": "ABC"}, autonomy_level=1)


def test_only_explicit_tool_execution_errors_become_bounded_results():
    from manisha.core.tool_registry import ToolExecutionError

    registry = registry_with_read_tool(
        lambda payload: (_ for _ in ()).throw(ToolExecutionError("private detail"))
    )
    result = registry.call("inventory.lookup", {"sku": "ABC"}, autonomy_level=1)
    assert result == {
        "status": "error",
        "reason": "The requested operation could not be completed.",
    }
