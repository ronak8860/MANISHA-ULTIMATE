from manisha.core.tool_registry import ToolRegistry


def test_openai_tool_definitions_expose_only_function_contract():
    registry = ToolRegistry()
    registry.register(
        name="excel.workbook_info",
        description="Inspect the active workbook",
        input_schema={
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: {"sheets": []},
    )

    assert registry.openai_tools() == [{
        "type": "function",
        "function": {
            "name": "excel.workbook_info",
            "description": "Inspect the active workbook",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    }]
