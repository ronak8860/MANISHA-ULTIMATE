import threading

import pytest

from manisha.core.vision_scene import (
    MAX_FRAME_BYTES, OpenCVCamera, VisionCameraError, VisionSession,
    scene_analysis_prompt, validate_analysis_interval, validate_camera_index,
    validate_frame,
)
from manisha.core.vision_tracking import (
    IoUTracker, VisionDetection, parse_yolov8_output,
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

    error_ready = threading.Event()
    session = VisionSession(
        analyze_frame=lambda frame, previous: "unused",
        on_result=lambda item: None,
        on_error=lambda message: (errors.append(message), error_ready.set()),
        camera_factory=BrokenCamera,
    )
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


def test_yolov8_parser_accepts_channel_first_output_and_maps_boxes():
    output = [[[320.0], [320.0], [160.0], [120.0], [0.91]]]
    detections = parse_yolov8_output(
        output, labels=["bottle"], image_width=1280, image_height=720,
        input_size=640, confidence_threshold=0.5,
    )
    assert len(detections) == 1
    assert detections[0].label == "bottle"
    assert detections[0].confidence == pytest.approx(0.91)
    assert detections[0].box == (480, 292, 800, 428)


def test_yolov8_parser_accepts_candidate_first_output_and_filters_scores():
    output = [
        [100.0, 100.0, 40.0, 40.0, 0.2, 0.8],
        [200.0, 200.0, 50.0, 50.0, 0.7, 0.1],
    ]
    detections = parse_yolov8_output(
        output, labels=["car", "bus"], image_width=640, image_height=640,
        confidence_threshold=0.5,
    )
    assert [(item.label, item.confidence) for item in detections] == [
        ("bus", pytest.approx(0.8)),
        ("car", pytest.approx(0.7)),
    ]


def test_yolov8_parser_suppresses_overlapping_same_class_boxes():
    output = [
        [100.0, 100.0, 80.0, 80.0, 0.95],
        [102.0, 102.0, 80.0, 80.0, 0.80],
        [300.0, 300.0, 40.0, 40.0, 0.70],
    ]
    detections = parse_yolov8_output(
        output, labels=["box"], image_width=640, image_height=640,
    )
    assert len(detections) == 2
    assert detections[0].confidence == pytest.approx(0.95)


@pytest.mark.parametrize("bad", [None, [], [[1, 2]], [[1, 2, 3, 4, 0.9, 0.1]]])
def test_yolov8_parser_rejects_invalid_or_incompatible_output(bad):
    with pytest.raises(ValueError):
        parse_yolov8_output(
            bad, labels=["object"], image_width=640, image_height=640,
        )


def test_yolov8_parser_rejects_invalid_threshold_and_dimensions():
    with pytest.raises(ValueError):
        parse_yolov8_output([[1, 2, 3, 4, 0.9]], labels=["x"], image_width=0, image_height=10)
    with pytest.raises(ValueError):
        parse_yolov8_output([[1, 2, 3, 4, 0.9]], labels=["x"], image_width=10, image_height=10, confidence_threshold=2)


def test_tracker_assigns_stable_ids_across_small_movements():
    tracker = IoUTracker(iou_threshold=0.2, max_missed_frames=2)
    first = tracker.update([VisionDetection("person", 0.9, (10, 10, 40, 50))])
    second = tracker.update([VisionDetection("person", 0.88, (12, 11, 42, 51))])
    assert first[0].track_id == second[0].track_id == 1
    assert second[0].movement == "moved"


def test_tracker_keeps_ids_for_multiple_objects_and_expires_lost_tracks():
    tracker = IoUTracker(iou_threshold=0.2, max_missed_frames=0)
    first = tracker.update([
        VisionDetection("car", 0.9, (0, 0, 30, 30)),
        VisionDetection("bus", 0.9, (100, 0, 130, 30)),
    ])
    assert [item.track_id for item in first] == [1, 2]
    next_frame = tracker.update([VisionDetection("bus", 0.9, (102, 0, 132, 30))])
    assert next_frame[0].track_id == 2
    tracker.update([])
    after_expiry = tracker.update([VisionDetection("bus", 0.9, (102, 0, 132, 30))])
    assert after_expiry[0].track_id == 3


def test_tracker_does_not_match_different_classes_or_duplicate_tracks():
    tracker = IoUTracker(iou_threshold=0.1)
    tracker.update([VisionDetection("car", 0.9, (0, 0, 50, 50))])
    result = tracker.update([
        VisionDetection("bus", 0.9, (0, 0, 50, 50)),
        VisionDetection("bus", 0.8, (1, 1, 51, 51)),
    ])
    assert len({item.track_id for item in result}) == 2
    assert all(item.track_id != 1 for item in result)


def test_vision_session_can_run_local_detection_without_cloud_provider():
    received = []
    ready = threading.Event()

    class FakeCamera:
        def __init__(self, index):
            pass
        def open(self):
            return self
        def read_jpeg(self):
            return JPEG
        def close(self):
            pass

    class FakeDetector:
        def detect_jpeg(self, frame):
            assert frame == JPEG
            return [VisionDetection("bottle", 0.9, (1, 2, 30, 40))]

    session = VisionSession(
        analyze_frame=None, local_detector=FakeDetector(),
        on_result=lambda item: (received.append(item), ready.set()),
        on_error=lambda error: pytest.fail(error),
        camera_factory=FakeCamera, interval=10,
    )
    session.start()
    assert ready.wait(1)
    session.stop(timeout=1)
    assert "bottle" in received[0]["analysis"]
    assert received[0]["local_detections"][0]["track_id"] == 1
    assert received[0]["local_detections"][0]["movement"] == "new"


@pytest.mark.parametrize("confidence", [-0.1, 1.1, float("nan"), True])
def test_detection_rejects_invalid_confidence(confidence):
    with pytest.raises(ValueError):
        VisionDetection("car", confidence, (0, 0, 10, 10))


def test_detection_rejects_invalid_boxes_and_track_ids():
    with pytest.raises(ValueError):
        VisionDetection("car", 0.9, (10, 10, 5, 5))
    with pytest.raises(ValueError):
        VisionDetection("car", 0.9, (0, 0, 10, 10), track_id=-1)


def test_tracker_reset_starts_a_fresh_track_id_sequence():
    tracker = IoUTracker()
    first = tracker.update([VisionDetection("car", 0.9, (0, 0, 20, 20))])
    assert first[0].track_id == 1
    tracker.reset()
    restarted = tracker.update([VisionDetection("car", 0.9, (0, 0, 20, 20))])
    assert restarted[0].track_id == 1


@pytest.mark.parametrize("timeout", [float("nan"), float("inf"), float("-inf"), True, "1", None])
def test_vision_session_stop_rejects_invalid_timeout(timeout):
    session = VisionSession(
        analyze_frame=lambda frame, previous: "scene",
        on_result=lambda item: None,
        on_error=lambda error: None,
    )
    with pytest.raises(ValueError, match="non-negative number"):
        session.stop(timeout=timeout)
