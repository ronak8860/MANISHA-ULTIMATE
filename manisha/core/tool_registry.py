"""Typed, permission-gated registry for MANISHA's built-in tools."""
from dataclasses import dataclass
from copy import deepcopy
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


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    action: dict
    handler: object


_SUPPORTED_TYPES = {"string", "integer", "number", "boolean", "object", "array"}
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
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Tool description is required.")
        if not callable(handler):
            raise ValueError("Tool handler must be callable.")
        schema = self._validate_schema_definition(input_schema)
        if not isinstance(action, dict):
            raise ValueError("Tool action policy must be an object.")
        kind = action.get("kind")
        if kind not in ALLOWED_ACTION_KINDS | ALWAYS_DENIED:
            raise ValueError("Tool action kind is unknown and must be reviewed.")
        if action.get("scope", "local") not in {"local", "external"}:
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
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(properties, dict) or not isinstance(required, list):
            raise ValueError("Tool schema properties and required fields are invalid.")
        if schema.get("additionalProperties", False) is not False:
            raise ValueError("Tool schemas must set additionalProperties to false.")
        if any(not isinstance(key, str) or not isinstance(value, dict)
               or value.get("type") not in _SUPPORTED_TYPES
               or set(value) - {"type", "enum", "description"}
               for key, value in properties.items()):
            raise ValueError("Each tool property needs a supported type.")
        if any(not isinstance(key, str) or key not in properties for key in required):
            raise ValueError("Required fields must exist in properties.")
        for key, value in properties.items():
            if "enum" in value and not isinstance(value["enum"], list):
                raise ValueError(f"Enum for property {key!r} must be a list.")
            if "description" in value and not isinstance(value["description"], str):
                raise ValueError(f"Description for property {key!r} must be text.")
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
    def _validate_payload(cls, schema, payload):
        if not isinstance(payload, dict):
            raise ToolValidationError("Tool input must be an object.")
        properties = schema["properties"]
        missing = set(schema["required"]) - set(payload)
        if missing:
            raise ToolValidationError("Missing required field(s): " + ", ".join(sorted(missing)))
        unexpected = set(payload) - set(properties)
        if unexpected:
            raise ToolValidationError("Unexpected input field(s): " + ", ".join(sorted(unexpected)))
        for key, value in payload.items():
            spec = properties[key]
            if not cls._matches_type(value, spec["type"]):
                raise ToolValidationError(f"Field {key!r} must be of type {spec['type']}.")
            if "enum" in spec and value not in spec["enum"]:
                raise ToolValidationError(f"Field {key!r} is not an allowed value.")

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
        result = spec.handler(dict(payload))
        return {"status": "success", "result": result}
