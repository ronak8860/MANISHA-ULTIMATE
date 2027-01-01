import pytest

from manisha.core.openultron_uia import control_record


def test_control_record_uses_center_coordinates_and_preserves_password_flag():
    record = control_record(
        name="Save",
        kind="ButtonControl",
        localized="button",
        rect=(10, 20, 110, 60),
        window_rect=(0, 0, 300, 200),
        is_password=False,
        is_enabled=True,
    )
    assert record == {
        "name": "Save",
        "control_type": "Button",
        "x": 60,
        "y": 40,
        "left": 10,
        "top": 20,
        "right": 110,
        "bottom": 60,
        "visible": True,
        "enabled": True,
        "is_password": False,
    }


def test_control_record_rejects_offscreen_or_invalid_geometry():
    assert control_record(
        name="Save", kind="ButtonControl", localized="button",
        rect=(400, 400, 500, 450), window_rect=(0, 0, 300, 200),
        is_password=False, is_enabled=True,
    ) is None
    assert control_record(
        name="Save", kind="ButtonControl", localized="button",
        rect=(10, 20, 10, 60), window_rect=(0, 0, 300, 200),
        is_password=False, is_enabled=True,
    ) is None


def test_control_record_includes_heading_but_excludes_unknown_unnamed_control():
    heading = control_record(
        name="Results", kind="TextControl", localized="heading",
        rect=(10, 20, 110, 60), window_rect=(0, 0, 300, 200),
        is_password=False, is_enabled=True,
    )
    unnamed = control_record(
        name="", kind="PaneControl", localized="pane",
        rect=(10, 20, 110, 60), window_rect=(0, 0, 300, 200),
        is_password=False, is_enabled=True,
    )
    assert heading["control_type"] == "Heading"
    assert unnamed is None


def test_control_record_keeps_named_edit_field_and_password_metadata():
    record = control_record(
        name="Password", kind="EditControl", localized="edit",
        rect=(10, 20, 110, 60), window_rect=(0, 0, 300, 200),
        is_password=True, is_enabled=False,
    )
    assert record["is_password"] is True
    assert record["enabled"] is False



def test_unknown_password_metadata_remains_unknown_for_edit_fields():
    record = control_record(
        name="Potential password", kind="EditControl", localized="edit",
        rect=(10, 20, 110, 60), window_rect=(0, 0, 300, 200),
        is_password=None, is_enabled=True,
    )
    assert record["is_password"] is None
