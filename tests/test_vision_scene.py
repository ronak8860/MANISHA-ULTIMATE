import threading

import pytest

from manisha.core.vision_scene import (
    MAX_FRAME_BYTES, OpenCVCamera, VisionCameraError, VisionSession,
    scene_analysis_prompt, validate_analysis_interval, validate_camera_index,
    validate_frame,
)

JPEG = b"\xff\xd8\xffcamera-frame"


def test_camera_index_is_bounded_and_rejects_boolean_values():
    assert validate_camera_index(0) == 0
    assert validate_camera_index(4) == 4
    for value in (-1, 5, True, "0", 0.5):
        with pytest.raises(ValueError):
            validate_camera_index(value)


def test_analysis_interval_is_bounded_and_rejects_boolean_values():
    assert validate_analysis_interval(2) == 2.0
    for value in (0, 1.49, 10.01, True, "2"):
        with pytest.raises(ValueError):
            validate_analysis_interval(value)


def test_camera_frames_must_be_jpeg_and_under_size_limit():
    assert validate_frame(JPEG) == JPEG
    with pytest.raises(VisionCameraError, match="JPEG"):
        validate_frame(b"not-an-image")
    with pytest.raises(VisionCameraError, match="2 MB"):
        validate_frame(b"\xff\xd8\xff" + b"x" * MAX_FRAME_BYTES)


def test_camera_adapter_reports_missing_optional_dependency(monkeypatch):
    import builtins
    original_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("not installed")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(VisionCameraError, match="vision extra"):
        OpenCVCamera().open()


def test_vision_session_streams_in_memory_frames_and_stops_cleanly():
    received = []
    ready = threading.Event()
    closed = threading.Event()

    class FakeCamera:
        def __init__(self, index):
            assert index == 0

        def open(self):
            return self

        def read_jpeg(self):
            return JPEG

        def close(self):
            closed.set()

    session = VisionSession(
        analyze_frame=lambda frame, previous: "Scene: a desk and a laptop.",
        on_result=lambda item: (received.append(item), ready.set()),
        on_error=lambda error: pytest.fail(error),
        camera_factory=FakeCamera,
        interval=10,
    )
    session.start()
    assert ready.wait(1)
    assert session.stop(timeout=1)
    assert received[0]["frame"] == JPEG
    assert received[0]["analysis"] == "Scene: a desk and a laptop."
    assert closed.is_set()
    assert not session.running


def test_vision_session_reports_camera_errors():
    errors = []

    class BrokenCamera:
        def __init__(self, index):
            pass

        def open(self):
            raise VisionCameraError("camera denied")

        def close(self):
            pass

    session = VisionSession(
        analyze_frame=lambda frame, previous: "unused",
        on_result=lambda item: None,
        on_error=errors.append,
        camera_factory=BrokenCamera,
    )
    error_ready = threading.Event()
    session._on_error = lambda message: (errors.append(message), error_ready.set())
    session.start()
    assert error_ready.wait(1)
    assert session.stop(timeout=1)
    assert errors == ["camera denied"]
    assert not session.running


def test_scene_prompt_avoids_identity_and_sensitive_trait_inference():
    prompt = scene_analysis_prompt()
    assert "never identify a person" in prompt
    assert "sensitive personal traits" in prompt
    assert "multiple frames" in prompt
    assert "first observation" in scene_analysis_prompt()
    assert "Earlier scene" in scene_analysis_prompt("Earlier scene")
