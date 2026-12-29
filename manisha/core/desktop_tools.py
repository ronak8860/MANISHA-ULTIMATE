"""Register guarded desktop actions for the trusted AI tool registry."""
import re

from manisha.core.desktop_control import DesktopControlError


_SENSITIVE_TASK_TERMS = re.compile(
    r"\b(pay|payment|payments|checkout|bank|banking|upi|transfer|purchase|buy|transaction|refund|otp|one[- ]time code|password|"
    r"passcode|credential|cvv|card number|security code|delete|remove|erase|format|install|admin|share|send|submit|publish|post)\b",
    re.IGNORECASE,
)


def _contains_user_coordinate(request, value):
    return re.search(
        rf"(?<![A-Za-z0-9]){re.escape(str(value))}(?![A-Za-z0-9])",
        request,
    ) is not None


def register_desktop_tools(registry, controller, *, user_request):
    """Register task-scoped desktop tools.

    Click coordinates and typed text must come verbatim from the user's request.
    This prevents the model from inventing coordinates or composing arbitrary
    text. Sensitive financial, external-send, and irreversible tasks cannot use desktop actions.
    """
    if not isinstance(user_request, str) or not user_request.strip():
        raise ValueError("The original user request is required.")
    request = user_request.strip()
    sensitive_task = bool(_SENSITIVE_TASK_TERMS.search(request))

    def click(payload):
        if sensitive_task:
            raise DesktopControlError(
                "Desktop clicking is disabled for sensitive or irreversible tasks."
            )
        x, y = payload["x"], payload["y"]
        if not (_contains_user_coordinate(request, x)
                and _contains_user_coordinate(request, y)):
            raise DesktopControlError(
                "Click coordinates must be explicitly supplied in the user's request."
            )
        controller.click(x, y)
        return {"action": "click", "x": x, "y": y}

    def press_key(payload):
        if sensitive_task:
            raise DesktopControlError(
                "Desktop keyboard control is disabled for sensitive or irreversible tasks."
            )
        key = payload["key"]
        controller.press_key(key)
        return {"action": "press_key", "key": key}

    def scroll(payload):
        if sensitive_task:
            raise DesktopControlError(
                "Desktop scrolling is disabled for sensitive or irreversible tasks."
            )
        amount = payload["amount"]
        controller.scroll(amount)
        return {"action": "scroll", "amount": amount}

    def type_text(payload):
        value = payload["text"]
        if sensitive_task:
            raise DesktopControlError(
                "Desktop text entry is disabled for sensitive or irreversible tasks."
            )
        if value.casefold() not in request.casefold():
            raise DesktopControlError(
                "Text entry must exactly match text provided by the user."
            )
        controller.type_text(value)
        return {"action": "type_text", "characters": len(value)}

    policy = {"kind": "write", "scope": "local", "reversible": True}
    registry.register(
        name="desktop.click",
        description=(
            "Click a screen coordinate explicitly written by the user in the current "
            "request. Never guess coordinates or use this for sensitive or irreversible tasks."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "User-specified horizontal screen coordinate."},
                "y": {"type": "integer", "description": "User-specified vertical screen coordinate."},
            },
            "required": ["x", "y"],
            "additionalProperties": False,
        },
        action=policy,
        handler=click,
    )
    registry.register(
        name="desktop.press_key",
        description="Press one allowlisted keyboard key or shortcut during the active task.",
        input_schema={
            "type": "object",
            "properties": {"key": {"type": "string", "description": "Allowlisted key or shortcut."}},
            "required": ["key"],
            "additionalProperties": False,
        },
        action=policy,
        handler=press_key,
    )
    registry.register(
        name="desktop.scroll",
        description="Scroll the active desktop window by a bounded number of wheel steps.",
        input_schema={
            "type": "object",
            "properties": {"amount": {"type": "integer", "description": "Wheel steps; positive up, negative down."}},
            "required": ["amount"],
            "additionalProperties": False,
        },
        action=policy,
        handler=scroll,
    )
    registry.register(
        name="desktop.type_text",
        description=(
            "Type only an exact text string supplied in the user's current request. "
            "Password/credential fields and sensitive tasks are blocked."
        ),
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Exact text supplied by the user."}},
            "required": ["text"],
            "additionalProperties": False,
        },
        action=policy,
        handler=type_text,
    )
