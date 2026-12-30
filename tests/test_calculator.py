import pytest

from manisha.core.calculator import CalculationError, calculate, register_calculator_tools
from manisha.core.tool_registry import ToolRegistry


@pytest.mark.parametrize(("expression", "expected"), [
    ("1 + 2 * 3", "7"),
    ("(1250 - 175) / 3", "358.33333333333333333333333333333333333333333333333"),
    ("sqrt(81) + abs(-4)", "13"),
    ("min(9, 3, 5) + max(1, 7)", "10"),
    ("round(12.345, 2)", "12.34"),
    ("2 ** 10", "1024"),
    ("10 // 3", "3"),
    ("10 % 3", "1"),
])
def test_calculate_supports_bounded_arithmetic(expression, expected):
    assert calculate(expression)["result"] == expected


@pytest.mark.parametrize("expression", [
    "__import__('os').system('whoami')",
    "open('secret.txt').read()",
    "x + 1",
    "1 / 0",
    "2 ** 101",
    "2 ** 1.5",
    "sqrt(-1)",
    "round(1.234, 13)",
    "True + 1",
    "1; 2",
    "9" * 501,
])
def test_calculate_rejects_code_unsafe_or_invalid_expressions(expression):
    with pytest.raises(CalculationError):
        calculate(expression)


def test_calculator_tool_uses_existing_permission_gate():
    registry = register_calculator_tools(ToolRegistry())
    result = registry.call("math.calculate", {"expression": "25 * 4"}, autonomy_level=1)
    assert result == {
        "status": "success",
        "result": {"expression": "25 * 4", "result": "100"},
    }


def test_calculator_tool_rejects_unexpected_input():
    registry = register_calculator_tools(ToolRegistry())
    with pytest.raises(ValueError):
        registry.call("math.calculate", {"expression": "1+1", "code": "bad"}, autonomy_level=1)
