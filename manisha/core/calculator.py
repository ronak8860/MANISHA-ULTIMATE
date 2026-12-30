"""Safe deterministic arithmetic for MANISHA; expressions are parsed, never evaluated."""
import ast
from decimal import Decimal, InvalidOperation, localcontext

_MAX_EXPRESSION_CHARS = 500
_MAX_NODES = 100
_MAX_DEPTH = 12
_MAX_MAGNITUDE = Decimal("1e100")
_MAX_EXPONENT = 100


class CalculationError(ValueError):
    """Raised when an arithmetic expression is invalid or outside safe bounds."""


def _bounded(value):
    if not value.is_finite() or abs(value) > _MAX_MAGNITUDE:
        raise CalculationError("Calculation result exceeds the supported numeric range.")
    return value


def _evaluate(node, depth=0, counter=None):
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > _MAX_NODES or depth > _MAX_DEPTH:
        raise CalculationError("Expression is too complex.")
    if isinstance(node, ast.Expression):
        return _evaluate(node.body, depth + 1, counter)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculationError("Only numeric constants are allowed.")
        try:
            return _bounded(Decimal(str(node.value)))
        except InvalidOperation as exc:
            raise CalculationError("Invalid numeric constant.") from exc
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand, depth + 1, counter)
        return _bounded(value if isinstance(node.op, ast.UAdd) else -value)
    if isinstance(node, ast.BinOp):
        left = _evaluate(node.left, depth + 1, counter)
        right = _evaluate(node.right, depth + 1, counter)
        try:
            with localcontext() as context:
                context.prec = 50
                if isinstance(node.op, ast.Add):
                    result = left + right
                elif isinstance(node.op, ast.Sub):
                    result = left - right
                elif isinstance(node.op, ast.Mult):
                    result = left * right
                elif isinstance(node.op, ast.Div):
                    result = left / right
                elif isinstance(node.op, ast.FloorDiv):
                    result = left // right
                elif isinstance(node.op, ast.Mod):
                    result = left % right
                elif isinstance(node.op, ast.Pow):
                    if right != right.to_integral_value() or abs(right) > _MAX_EXPONENT:
                        raise CalculationError("Exponent must be an integer between -100 and 100.")
                    result = left ** int(right)
                else:
                    raise CalculationError("This arithmetic operator is not supported.")
                return _bounded(result)
        except (InvalidOperation, ZeroDivisionError, OverflowError) as exc:
            raise CalculationError("The expression cannot be calculated.") from exc
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise CalculationError("Only simple allowlisted math functions are supported.")
        name = node.func.id
        if name not in {"abs", "sqrt", "min", "max", "round"}:
            raise CalculationError("This math function is not allowed.")
        values = [_evaluate(item, depth + 1, counter) for item in node.args]
        try:
            if name == "abs" and len(values) == 1:
                result = abs(values[0])
            elif name == "sqrt" and len(values) == 1 and values[0] >= 0:
                result = values[0].sqrt()
            elif name == "min" and 1 <= len(values) <= 20:
                result = min(values)
            elif name == "max" and 1 <= len(values) <= 20:
                result = max(values)
            elif name == "round" and len(values) in (1, 2):
                digits = int(values[1]) if len(values) == 2 else 0
                if len(values) == 2 and (values[1] != digits or abs(digits) > 12):
                    raise CalculationError("round precision must be an integer between -12 and 12.")
                result = values[0].quantize(Decimal(1).scaleb(-digits))
            else:
                raise CalculationError("Invalid arguments for this math function.")
            return _bounded(result)
        except (InvalidOperation, ValueError, OverflowError) as exc:
            if isinstance(exc, CalculationError):
                raise
            raise CalculationError("The math function could not be evaluated.") from exc
    raise CalculationError("Only bounded arithmetic and allowlisted math functions are supported.")


def calculate(expression):
    if not isinstance(expression, str) or not expression.strip() or len(expression) > _MAX_EXPRESSION_CHARS:
        raise CalculationError("Expression must contain 1–500 characters.")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, TypeError) as exc:
        raise CalculationError("Expression syntax is invalid.") from exc
    try:
        with localcontext() as context:
            context.prec = 50
            value = _evaluate(tree)
    except (InvalidOperation, OverflowError) as exc:
        raise CalculationError("The expression cannot be calculated.") from exc
    result = format(value, "f")
    if "." in result:
        result = result.rstrip("0").rstrip(".")
    return {"expression": expression.strip(), "result": result or "0"}


def register_calculator_tools(registry):
    """Register one deterministic calculator in the normal permission-gated tool registry."""
    registry.register(
        name="math.calculate",
        description=(
            "Evaluate a bounded arithmetic expression with exact decimal arithmetic. "
            "Supports +, -, *, /, //, %, integer powers, parentheses, abs, sqrt, min, max and round. "
            "Does not execute Python code or access files, network or system resources."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "A numeric expression up to 500 characters."}
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: calculate(payload["expression"]),
    )
    return registry
