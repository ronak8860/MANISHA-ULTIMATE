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
