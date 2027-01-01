"""Typed, permission-gated registry for MANISHA's built-in tools."""
from dataclasses import dataclass
from copy import deepcopy
import json
import math
import re

from manisha.core.permissions import evaluate_permission
from manisha.core.full_control import (
    ALLOWED_ACTION_KINDS, ALWAYS_DENIED, evaluate_full_control_action,
)
from manisha.core.native_runtime import classify_protected_action


class ToolNotFoundError(KeyError):
    """Raised when a requested tool is not registered."""


class ToolValidationError(ValueError):
    """Raised when a tool payload does not match its input contract."""


class ToolExecutionError(Exception):
    """A deliberately bounded operational failure safe to return to a tool caller."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    action: dict
    handler: object


_SUPPORTED_TYPES = {"string", "integer", "number", "boolean", "object", "array"}
_MAX_TOOL_DESCRIPTION = 1024
_MAX_SCHEMA_FIELDS = 64
_MAX_ENUM_VALUES = 100
_MAX_INPUT_BYTES = 262144
_MAX_INPUT_DEPTH = 8
_MAX_INPUT_NODES = 4096
_MAX_STRING_LENGTH = 50000
_MAX_OBJECT_KEYS = 128
_MAX_ARRAY_ITEMS = 256
_SENSITIVE_FIELD_PARTS = {
    "password", "passwd", "passphrase", "passcode", "credential", "credentials",
    "otp", "cvv", "pin", "token", "secret", "authorization", "auth", "cookie",
    "session", "payment", "payment_method", "bank_account", "routing_number",
    "account_number", "security_code", "api_key", "client_secret", "card",
    "card_number", "credit_card", "debit_card", "bearer",
}
_PAYMENT_TOOL_NAME = re.compile(
    r"(?:^|[._-])(payments?|purchases?|buy|checkout|money_transfer|bank_transfer|"
    r"fund_transfer|transfer_funds|wallet|card_payment|passwords?|credentials?|"
    r"secrets?|otp|cvv|pin|auth|token)(?:[._-]|$)",
    re.IGNORECASE,
)


def _is_sensitive_field(name):
    if not isinstance(name, str):
        return False
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", normalized).strip("_").casefold()
    parts = set(normalized.split("_"))
    return bool(parts & _SENSITIVE_FIELD_PARTS) or normalized in _SENSITIVE_FIELD_PARTS


def _contains_sensitive_payload_key(payload):
    """Inspect nested mappings/lists; fail closed on pathological payload depth/size."""
    pending = [(payload, 0)]
    visited = 0
    while pending:
        value, depth = pending.pop()
        visited += 1
        if visited > 4096 or depth > 16:
            return True
        if isinstance(value, dict):
            for key, child in value.items():
                if _is_sensitive_field(key):
                    return True
                if isinstance(child, (dict, list, tuple)):
                    pending.append((child, depth + 1))
        elif isinstance(value, (list, tuple)):
            pending.extend((child, depth + 1) for child in value
                           if isinstance(child, (dict, list, tuple)))
    return False



class ToolRegistry:
    """In-process registry. Tools must be registered by trusted application code."""

    def __init__(self):
        self._tools = {}

    def register(self, name, description, input_schema, action, handler):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,63}", name):
            raise ValueError("Tool name must be a lowercase identifier.")
        if name in self._tools:
            raise ValueError(f"Tool {name!r} is already registered.")
        if (not isinstance(description, str) or not description.strip()
                or len(description) > _MAX_TOOL_DESCRIPTION):
            raise ValueError("Tool description must be non-empty text within the supported length.")
        if not callable(handler):
            raise ValueError("Tool handler must be callable.")
        schema = self._validate_schema_definition(input_schema)
        if (not isinstance(action, dict)
                or set(action) - {"kind", "scope", "reversible", "consequential"}):
            raise ValueError("Tool action metadata contains unsupported fields.")
        kind = action.get("kind")
        scope = action.get("scope", "local")
        if not isinstance(kind, str) or kind not in ALLOWED_ACTION_KINDS | ALWAYS_DENIED:
            raise ValueError("Tool action kind is unknown and must be reviewed.")
        if not isinstance(scope, str) or scope not in {"local", "external"}:
            raise ValueError("Tool action scope must be local or external.")
        for flag in ("reversible", "consequential"):
            if flag in action and not isinstance(action[flag], bool):
                raise ValueError(f"Tool action flag {flag!r} must be boolean.")
        self._tools[name] = ToolSpec(
            name=name, description=description.strip(),
            input_schema=deepcopy(schema), action=deepcopy(action),
            handler=handler,
        )

    @staticmethod
    def _validate_schema_definition(schema):
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise ValueError("Tool input schema must describe an object.")
        if set(schema) - {"type", "properties", "required", "additionalProperties"}:
            raise ValueError("Tool schema contains unsupported metadata.")
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if (not isinstance(properties, dict) or not isinstance(required, list)
                or len(properties) > _MAX_SCHEMA_FIELDS
                or len(required) > _MAX_SCHEMA_FIELDS):
            raise ValueError("Tool schema properties and required fields must be bounded.")
        if any(not isinstance(key, str) for key in required):
            raise ValueError("Required fields must be text names.")
        if len(required) != len(set(required)):
            raise ValueError("Tool schema required fields contain duplicate entries.")
        if schema.get("additionalProperties", False) is not False:
            raise ValueError("Tool schemas must set additionalProperties to false.")
        allowed_property_fields = {
            "type", "enum", "description", "minimum", "maximum", "maxLength", "items"
        }
        for key, value in properties.items():
            if (not isinstance(key, str) or not key or len(key) > 128
                    or not isinstance(value, dict)
                    or not isinstance(value.get("type"), str)
                    or value.get("type") not in _SUPPORTED_TYPES
                    or set(value) - allowed_property_fields):
                raise ValueError("Each tool property needs a supported type.")
            expected = value["type"]
            for bound in ("minimum", "maximum"):
                if bound in value:
                    bound_value = value[bound]
                    if (expected not in {"integer", "number"}
                            or isinstance(bound_value, bool)
                            or not isinstance(bound_value, (int, float))
                            or (isinstance(bound_value, float) and not math.isfinite(bound_value))):
                        raise ValueError(f"{bound} for property {key!r} must be a finite numeric bound.")
            if ("minimum" in value and "maximum" in value
                    and value["minimum"] > value["maximum"]):
                raise ValueError(f"Numeric bounds for property {key!r} are inverted.")
            if "maxLength" in value:
                limit = value["maxLength"]
                if (expected != "string" or isinstance(limit, bool)
                        or not isinstance(limit, int) or not 0 <= limit <= _MAX_STRING_LENGTH):
                    raise ValueError(f"maxLength for property {key!r} must be a bounded string length.")
            if "items" in value:
                item_spec = value["items"]
                if (expected != "array" or not isinstance(item_spec, dict)
                        or set(item_spec) != {"type"}
                        or item_spec.get("type") not in {"string", "integer", "number", "boolean"}):
                    raise ValueError(f"Array items for property {key!r} need a supported scalar type.")
        if any(not isinstance(key, str) or key not in properties for key in required):
            raise ValueError("Required fields must exist in properties.")
        for key, value in properties.items():
            if "enum" in value:
                enum = value["enum"]
                if not isinstance(enum, list) or len(enum) > _MAX_ENUM_VALUES:
                    raise ValueError(f"Enum for property {key!r} must be a bounded list.")
                expected = value["type"]
                if any(not ToolRegistry._matches_type(item, expected)
                       or isinstance(item, (dict, list))
                       or (isinstance(item, float) and not math.isfinite(item))
                       or (isinstance(item, str) and len(item) > 256)
                       for item in enum):
                    raise ValueError(f"Enum for property {key!r} contains an invalid value.")
                typed = [(type(item).__name__, item) for item in enum]
                if len(typed) != len(set(typed)):
                    raise ValueError(f"Enum for property {key!r} contains duplicate values.")
            if ("description" in value
                    and (not isinstance(value["description"], str)
                         or len(value["description"]) > 512)):
                raise ValueError(f"Description for property {key!r} must be bounded text.")
        return {"type": "object", "properties": deepcopy(properties),
                "required": list(required), "additionalProperties": False}

    @staticmethod
    def _matches_type(value, expected):
        if expected == "string":
            return isinstance(value, str)
        if expected == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if expected == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected == "boolean":
            return isinstance(value, bool)
        if expected == "object":
            return isinstance(value, dict)
        if expected == "array":
            return isinstance(value, list)
        return False

    @classmethod
    def _validate_json_value(cls, value, *, depth=0, budget=None):
        if budget is None:
            budget = [0]
        budget[0] += 1
        if budget[0] > _MAX_INPUT_NODES:
            raise ToolValidationError("Tool input contains too many values.")
        if depth > _MAX_INPUT_DEPTH:
            raise ToolValidationError("Tool input nesting exceeds the supported depth.")
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, str):
            if len(value) > _MAX_STRING_LENGTH:
                raise ToolValidationError("Tool input text exceeds the supported length.")
            return
        if isinstance(value, int) and not isinstance(value, bool):
            if value.bit_length() > 256:
                raise ToolValidationError("Tool input integer exceeds the supported range.")
            return
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ToolValidationError("Tool input numbers must be finite.")
            return
        if type(value) is dict:
            if len(value) > _MAX_OBJECT_KEYS:
                raise ToolValidationError("Tool input object contains too many fields.")
            for key, child in value.items():
                if not isinstance(key, str) or not key or len(key) > 128:
                    raise ToolValidationError("Tool input object keys must be bounded text.")
                cls._validate_json_value(child, depth=depth + 1, budget=budget)
            return
        if type(value) is list:
            if len(value) > _MAX_ARRAY_ITEMS:
                raise ToolValidationError("Tool input array contains too many items.")
            for child in value:
                cls._validate_json_value(child, depth=depth + 1, budget=budget)
            return
        raise ToolValidationError("Tool input must contain JSON-compatible values only.")

    @classmethod
    def _validate_payload(cls, schema, payload):
        if type(payload) is not dict:
            raise ToolValidationError("Tool input must be an object.")
        if len(payload) > _MAX_SCHEMA_FIELDS:
            raise ToolValidationError("Tool input contains too many top-level fields.")
        if any(not isinstance(key, str) or not key or len(key) > 128
               for key in payload):
            raise ToolValidationError("Tool input field names must be bounded text.")
        properties = schema["properties"]
        missing = set(schema["required"]) - set(payload)
        if missing:
            raise ToolValidationError("Missing required field(s): " + ", ".join(sorted(missing)))
        unexpected = set(payload) - set(properties)
        if unexpected:
            raise ToolValidationError("Unexpected input field(s): " + ", ".join(sorted(unexpected)))
        budget = [0]
        for key, value in payload.items():
            spec = properties[key]
            if not cls._matches_type(value, spec["type"]):
                raise ToolValidationError(f"Field {key!r} must be of type {spec['type']}.")
            if "enum" in spec and not any(
                    type(value) is type(option) and value == option
                    for option in spec["enum"]):
                raise ToolValidationError(f"Field {key!r} is not an allowed value.")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if "minimum" in spec and value < spec["minimum"]:
                    raise ToolValidationError(f"Field {key!r} must be at least {spec['minimum']}.")
                if "maximum" in spec and value > spec["maximum"]:
                    raise ToolValidationError(f"Field {key!r} must be at most {spec['maximum']}.")
            if isinstance(value, str) and "maxLength" in spec and len(value) > spec["maxLength"]:
                raise ToolValidationError(f"Field {key!r} exceeds its maximum length.")
            if isinstance(value, list) and "items" in spec:
                item_type = spec["items"]["type"]
                if any(not cls._matches_type(item, item_type) for item in value):
                    raise ToolValidationError(f"Every item in field {key!r} must be of type {item_type}.")
            cls._validate_json_value(value, depth=1, budget=budget)
        try:
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, UnicodeEncodeError) as exc:
            raise ToolValidationError("Tool input could not be encoded as safe JSON.") from exc
        if len(encoded) > _MAX_INPUT_BYTES:
            raise ToolValidationError("Tool input exceeds the maximum allowed size.")

    def describe(self):
        """Return safe metadata only; handlers and secrets are never exposed."""
        return [
            {"name": spec.name, "description": spec.description,
             "input_schema": deepcopy(spec.input_schema), "action": deepcopy(spec.action)}
            for spec in self._tools.values()
        ]

    def openai_tools(self):
        """Return provider-compatible function schemas, excluding internal policy data."""
        return [
            {"type": "function", "function": {
                "name": spec.name, "description": spec.description,
                "parameters": deepcopy(spec.input_schema),
            }}
            for spec in self._tools.values()
        ]

    def call(self, name, payload, autonomy_level=1, approved=False,
             full_control_enabled=False, task_active=False, emergency_stopped=False):
        spec = self._tools.get(name)
        if spec is None:
            raise ToolNotFoundError(name)
        self._validate_payload(spec.input_schema, payload)
        protected_fields = [
            field for field in spec.input_schema["properties"]
            if _is_sensitive_field(field)
        ]
        nested_sensitive_payload = _contains_sensitive_payload_key(payload)
        # The Rust mirror may only add a denial. Its absence or a negative
        # classification never overrides Python's mandatory protection checks.
        rust_protected = classify_protected_action(spec.name)
        if (rust_protected is True or
                spec.action.get("kind") in {"payment", "credential", "password"}
                or protected_fields or nested_sensitive_payload
                or _PAYMENT_TOOL_NAME.search(spec.name)):
            return {
                "status": "denied",
                "reason": "Payment, password and credential operations are never automated.",
            }
        if full_control_enabled:
            decision = evaluate_full_control_action(
                spec.action, enabled=True, task_active=task_active,
                approved=approved, emergency_stopped=emergency_stopped,
            )
        else:
            decision = evaluate_permission(spec.action, autonomy_level, approved)
        if decision["decision"] != "allow":
            status = "denied" if decision["decision"] == "deny" else decision["decision"]
            return {"status": status, "reason": decision["reason"]}
        try:
            result = spec.handler(deepcopy(payload))
        except (KeyError, ToolExecutionError):
            # Only explicitly classified operational failures are converted.
            # Validation, authorization and safety exceptions must reach callers.
            return {"status": "error", "reason": "The requested operation could not be completed."}
        return {"status": "success", "result": result}
