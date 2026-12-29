"""Guarded dropdown, checkbox and radio controls for Windows UI Automation."""
import re

from manisha.core.desktop_control import DesktopControlError
from manisha.core.desktop_tools import _SENSITIVE_TASK_TERMS


def register_browser_choice_tools(registry, controller, *, user_request):
    request = user_request.strip()
    sensitive = bool(_SENSITIVE_TASK_TERMS.search(request))

    def _target(payload, expected_type):
        if sensitive:
            raise DesktopControlError("Browser choice controls are disabled for sensitive or irreversible tasks.")
        name = payload["control_name"].strip()
        if not name or name.casefold() not in request.casefold():
            raise DesktopControlError("The exact control name must be included in the user's request.")
        matches = [
            item for item in controller.inspect_controls(query=name, limit=40)
            if item["name"].casefold() == name.casefold()
            and item["control_type"].casefold() == expected_type.casefold()
            and item["visible"] and item["enabled"]
        ]
        if len(matches) != 1:
            raise DesktopControlError("The requested control is not a unique visible enabled control of the required type.")
        return name

    def select_option(payload):
        name = _target(payload, "ComboBox")
        option = payload["option"].strip()
        if not option or option.casefold() not in request.casefold():
            raise DesktopControlError("The exact option must be supplied by the user.")
        if not re.search(r"\b(select|choose)\b", request, re.IGNORECASE):
            raise DesktopControlError("The user must explicitly request selecting a dropdown option.")
        controller.operate_control(name, "select_option", option)
        return {"action": "select_browser_option", "control_name": name, "option": option}

    def set_checkbox(payload):
        name = _target(payload, "CheckBox")
        checked = payload["checked"]
        if not isinstance(checked, bool):
            raise DesktopControlError("Checkbox state must be true or false.")
        state_words = (r"\b(check|enable|tick)\b", r"\b(uncheck|disable|untick)\b")
        requested = True if any(re.search(p, request, re.IGNORECASE) for p in state_words[:1]) else False if any(
            re.search(p, request, re.IGNORECASE) for p in state_words[1:]
        ) else None
        if requested is None or requested is not checked:
            raise DesktopControlError("The requested check or uncheck state must be explicit.")
        controller.operate_control(name, "set_checkbox", checked)
        return {"action": "set_browser_checkbox", "control_name": name, "checked": checked}

    def select_radio(payload):
        name = _target(payload, "RadioButton")
        if not re.search(r"\b(select|choose)\b", request, re.IGNORECASE):
            raise DesktopControlError("The user must explicitly request selecting the radio option.")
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
        description="Check or uncheck one unique visible enabled CheckBox only when the user explicitly names the checkbox and desired state.",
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
