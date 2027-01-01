"""Guarded dropdown, checkbox and radio controls for Windows UI Automation."""
import re

from manisha.core.desktop_control import DesktopControlError
from manisha.core.desktop_tools import _SENSITIVE_TASK_TERMS


def register_browser_choice_tools(registry, controller, *, user_request):
    if not isinstance(user_request, str) or not user_request.strip():
        raise ValueError("The original user request is required.")
    request = user_request.strip()
    sensitive = bool(_SENSITIVE_TASK_TERMS.search(request))

    def _target(payload, expected_type):
        if sensitive:
            raise DesktopControlError("Browser choice controls are disabled for payment or credential tasks.")
        if not isinstance(payload, dict):
            raise DesktopControlError("Browser choice input must be an object.")
        name = payload.get("control_name")
        if not isinstance(name, str):
            raise DesktopControlError("A visible control name is required.")
        name = name.strip()
        if not name or len(name) > 120 or "\x00" in name:
            raise DesktopControlError("Control name must be non-empty and at most 120 characters.")
        if name.casefold() not in request.casefold():
            raise DesktopControlError("The control name must be explicitly identified in the user's request.")
        matches = [
            item for item in controller.inspect_controls(query=name, limit=40)
            if item["name"].casefold() == name.casefold()
            and item["control_type"].casefold() == expected_type.casefold()
            and item["visible"] and item["enabled"]
        ]
        if len(matches) != 1:
            raise DesktopControlError("The requested control is not a unique visible enabled control of the required type.")
        return name

    def _explicit_control_intent(action_words, name):
        action = r"(?:" + "|".join(action_words) + r")"
        escaped_name = re.escape(name)
        return bool(
            re.search(r"\b" + action + r"\b.{0,100}\b" + escaped_name + r"\b", request, re.IGNORECASE)
            or re.search(r"\b" + escaped_name + r"\b.{0,100}\b" + action + r"\b", request, re.IGNORECASE)
        )

    def select_option(payload):
        name = _target(payload, "ComboBox")
        option = payload.get("option")
        if not isinstance(option, str):
            raise DesktopControlError("The exact option must be supplied by the user.")
        option = option.strip()
        if not option or len(option) > 120 or "\x00" in option or option.casefold() not in request.casefold():
            raise DesktopControlError("The exact option must be supplied by the user.")
        if not _explicit_control_intent(("select", "choose"), option) or name.casefold() not in request.casefold():
            raise DesktopControlError("The user must explicitly request selecting this option in this dropdown.")
        controller.operate_control(name, "select_option", option)
        return {"action": "select_browser_option", "control_name": name, "option": option}

    def set_checkbox(payload):
        name = _target(payload, "CheckBox")
        checked = payload.get("checked")
        if not isinstance(checked, bool):
            raise DesktopControlError("Checkbox state must be true or false.")
        positive = _explicit_control_intent(("check", "enable", "tick"), name)
        negative = _explicit_control_intent(("uncheck", "disable", "untick"), name)
        if positive == negative or checked != positive:
            raise DesktopControlError("The requested check or uncheck state must be explicit for this control.")
        controller.operate_control(name, "set_checkbox", checked)
        return {"action": "set_browser_checkbox", "control_name": name, "checked": checked}

    def select_radio(payload):
        name = _target(payload, "RadioButton")
        if not _explicit_control_intent(("select", "choose"), name):
            raise DesktopControlError("The user must explicitly request selecting this radio option.")
        controller.operate_control(name, "select_radio")
        return {"action": "select_browser_radio", "control_name": name}

    registry.register(
        name="desktop.select_browser_option",
        description="Select an exact user-named option in one unique visible enabled ComboBox in the active window. Never submit the form.",
        input_schema={"type": "object", "properties": {
            "control_name": {"type": "string"}, "option": {"type": "string"}
        }, "required": ["control_name", "option"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=select_option,
    )
    registry.register(
        name="desktop.set_browser_checkbox",
        description="Check or uncheck one unique visible enabled CheckBox when the user explicitly requests the desired state.",
        input_schema={"type": "object", "properties": {
            "control_name": {"type": "string"}, "checked": {"type": "boolean"}
        }, "required": ["control_name", "checked"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=set_checkbox,
    )
    registry.register(
        name="desktop.select_browser_radio",
        description="Select one unique visible enabled RadioButton explicitly named by the user. Never submit the form.",
        input_schema={"type": "object", "properties": {
            "control_name": {"type": "string"}
        }, "required": ["control_name"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=select_radio,
    )
