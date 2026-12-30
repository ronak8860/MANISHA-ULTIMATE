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
