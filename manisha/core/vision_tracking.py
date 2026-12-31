"""Optional local YOLOv8-ONNX detection and lightweight IoU object tracking.

The model and label file must be supplied by the user. This module never downloads
weights, sends frames to a service, writes camera frames, or performs face identity.
"""
from dataclasses import dataclass, replace
from pathlib import Path
import math


MODEL_INPUT_SIZE = 640
MAX_LABELS = 1000
MAX_DETECTIONS = 100
MAX_MODEL_BYTES = 512 * 1024 * 1024
NMS_IOU_THRESHOLD = 0.45


@dataclass(frozen=True)
class VisionDetection:
    label: str
    confidence: float
    box: tuple
    track_id: int = 0
    movement: str = "new"

    def __post_init__(self):
        if not isinstance(self.label, str) or not self.label.strip() or len(self.label) > 80:
            raise ValueError("Detection labels must be non-empty text up to 80 characters.")
        if not _finite_number(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Detection confidence must be between 0 and 1.")
        if (
            not isinstance(self.box, tuple) or len(self.box) != 4
            or any(isinstance(value, bool) or not isinstance(value, int) for value in self.box)
            or self.box[0] < 0 or self.box[1] < 0
            or self.box[2] <= self.box[0] or self.box[3] <= self.box[1]
        ):
            raise ValueError("Detection boxes must be positive integer (left, top, right, bottom) coordinates.")
        if isinstance(self.track_id, bool) or not isinstance(self.track_id, int) or self.track_id < 0:
            raise ValueError("Track IDs must be non-negative integers.")
        if self.movement not in ("new", "moved", "stationary"):
            raise ValueError("Detection movement must be new, moved or stationary.")


def _finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_labels(labels):
    if not isinstance(labels, (list, tuple)) or not labels or len(labels) > MAX_LABELS:
        raise ValueError("Provide between 1 and 1,000 model labels.")
    cleaned = []
    for label in labels:
        if not isinstance(label, str):
            raise ValueError("Model labels must be text.")
        label = label.strip()
        if not label or len(label) > 80 or any(ord(char) < 32 for char in label):
            raise ValueError("Model labels must be non-empty plain text up to 80 characters.")
        cleaned.append(label)
    return cleaned


def _intersection_over_union(first, second):
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    area_first = max(0, first[2] - first[0]) * max(0, first[3] - first[1])
    area_second = max(0, second[2] - second[0]) * max(0, second[3] - second[1])
    union = area_first + area_second - intersection
    return intersection / union if union else 0.0


def parse_yolov8_output(
    output, *, labels, image_width, image_height, input_size=MODEL_INPUT_SIZE,
    confidence_threshold=0.35,
):
    """Parse YOLOv8 output [1, 4+classes, candidates] or [1, candidates, 4+classes]."""
    labels = _validate_labels(labels)
    if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in (image_width, image_height, input_size)):
        raise ValueError("Image dimensions and model input size must be positive integers.")
    if not _finite_number(confidence_threshold) or not 0.0 < confidence_threshold <= 1.0:
        raise ValueError("Confidence threshold must be between 0 and 1.")
    if hasattr(output, "tolist"):
        output = output.tolist()
    if not isinstance(output, (list, tuple)) or not output:
        raise ValueError("Model returned an empty or unsupported output.")
    if len(output) == 1 and isinstance(output[0], (list, tuple)):
        output = output[0]
    if not isinstance(output, (list, tuple)) or not output:
        raise ValueError("Model returned an empty or unsupported output.")
    expected = 4 + len(labels)
    first = output[0]
    if not isinstance(first, (list, tuple)):
        raise ValueError("Model output has an unsupported shape.")
    if len(output) == expected and len(first) != expected:
        rows = [list(candidate) for candidate in zip(*output)]
    elif len(first) == expected:
        rows = output
    else:
        raise ValueError("Model output does not match the supplied YOLOv8 labels.")
    scale_x = image_width / float(input_size)
    scale_y = image_height / float(input_size)
    candidates = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != expected:
            continue
        if not all(_finite_number(value) for value in row):
            continue
        scores = row[4:]
        class_index = max(range(len(scores)), key=scores.__getitem__)
        confidence = float(scores[class_index])
        if confidence < confidence_threshold or confidence > 1.0:
            continue
        center_x, center_y, width, height = map(float, row[:4])
        if width <= 0 or height <= 0:
            continue
        left = max(0, min(image_width, round((center_x - width / 2) * scale_x)))
        top = max(0, min(image_height, round((center_y - height / 2) * scale_y)))
        right = max(0, min(image_width, round((center_x + width / 2) * scale_x)))
        bottom = max(0, min(image_height, round((center_y + height / 2) * scale_y)))
        if right > left and bottom > top:
            candidates.append(VisionDetection(labels[class_index], confidence, (left, top, right, bottom)))
    candidates.sort(key=lambda item: item.confidence, reverse=True)
    kept = []
    for candidate in candidates:
        if any(
            existing.label == candidate.label
            and _intersection_over_union(existing.box, candidate.box) > NMS_IOU_THRESHOLD
            for existing in kept
        ):
            continue
        kept.append(candidate)
        if len(kept) >= MAX_DETECTIONS:
            break
    return kept


class IoUTracker:
    """Greedy class-aware IoU tracker with bounded missed-frame retention."""

    def __init__(self, *, iou_threshold=0.3, max_missed_frames=3):
        if not _finite_number(iou_threshold) or not 0.0 < iou_threshold <= 1.0:
            raise ValueError("IoU threshold must be between 0 and 1.")
        if isinstance(max_missed_frames, bool) or not isinstance(max_missed_frames, int) or not 0 <= max_missed_frames <= 30:
            raise ValueError("Missed-frame retention must be an integer from 0 to 30.")
        self.iou_threshold = float(iou_threshold)
        self.max_missed_frames = max_missed_frames
        self._next_id = 1
        self._tracks = {}

    def reset(self):
        self._tracks.clear()
        self._next_id = 1

    def update(self, detections):
        if not isinstance(detections, (list, tuple)) or len(detections) > MAX_DETECTIONS:
            raise ValueError("Tracker accepts at most 100 detections per frame.")
        if any(not isinstance(item, VisionDetection) for item in detections):
            raise ValueError("Tracker inputs must be VisionDetection records.")
        for track in self._tracks.values():
            track["missed"] += 1
        candidates = []
        for detection_index, detection in enumerate(detections):
            for track_id, track in self._tracks.items():
                if track["label"] != detection.label:
                    continue
                overlap = _intersection_over_union(track["box"], detection.box)
                if overlap >= self.iou_threshold:
                    candidates.append((overlap, detection_index, track_id))
        candidates.sort(reverse=True)
        assigned_detections = set()
        assigned_tracks = set()
        matched = {}
        for overlap, detection_index, track_id in candidates:
            if detection_index in assigned_detections or track_id in assigned_tracks:
                continue
            assigned_detections.add(detection_index)
            assigned_tracks.add(track_id)
            matched[detection_index] = track_id
        output = []
        for index, detection in enumerate(detections):
            track_id = matched.get(index)
            if track_id is None:
                track_id = self._next_id
                self._next_id += 1
                movement = "new"
            else:
                previous_box = self._tracks[track_id]["box"]
                old_center = ((previous_box[0] + previous_box[2]) / 2, (previous_box[1] + previous_box[3]) / 2)
                new_center = ((detection.box[0] + detection.box[2]) / 2, (detection.box[1] + detection.box[3]) / 2)
                movement = "moved" if old_center != new_center else "stationary"
            self._tracks[track_id] = {
                "label": detection.label, "box": detection.box, "missed": 0,
            }
            output.append(replace(detection, track_id=track_id, movement=movement))
        expired = [
            track_id for track_id, track in self._tracks.items()
            if track["missed"] > self.max_missed_frames
        ]
        for track_id in expired:
            del self._tracks[track_id]
        return output


class OpenCVDnnDetector:
    """Run a user-supplied YOLOv8 ONNX model locally through OpenCV DNN."""

    def __init__(self, model_path, labels_path, *, confidence_threshold=0.35, cv2_module=None):
        self.model_path = Path(model_path).expanduser().resolve()
        self.labels_path = Path(labels_path).expanduser().resolve()
        if self.model_path.suffix.lower() != ".onnx" or not self.model_path.is_file():
            raise ValueError("Select an existing YOLOv8 ONNX model file.")
        if self.model_path.stat().st_size > MAX_MODEL_BYTES:
            raise ValueError("ONNX model exceeds the 512 MB safety limit.")
        if not self.labels_path.is_file():
            raise ValueError("Select an existing plain-text labels file.")
        if self.labels_path.stat().st_size > 128 * 1024:
            raise ValueError("Labels file exceeds the 128 KB safety limit.")
        self.labels = _validate_labels(self.labels_path.read_text(encoding="utf-8").splitlines())
        if not _finite_number(confidence_threshold) or not 0.0 < confidence_threshold <= 1.0:
            raise ValueError("Confidence threshold must be between 0 and 1.")
        if cv2_module is None:
            try:
                import cv2 as cv2_module
            except ImportError as exc:
                raise RuntimeError("Install the free vision extra to use local object detection.") from exc
        self._cv2 = cv2_module
        self._net = self._cv2.dnn.readNetFromONNX(str(self.model_path))
        self.confidence_threshold = float(confidence_threshold)

    def detect_jpeg(self, frame_bytes):
        if not isinstance(frame_bytes, bytes) or not frame_bytes.startswith(b"\xff\xd8\xff") or len(frame_bytes) > 2 * 1024 * 1024:
            raise ValueError("Detector requires a valid JPEG frame no larger than 2 MB.")
        import numpy as np
        image = self._cv2.imdecode(np.frombuffer(frame_bytes, dtype=np.uint8), self._cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Could not decode the camera frame for local detection.")
        height, width = image.shape[:2]
        blob = self._cv2.dnn.blobFromImage(
            image, scalefactor=1.0 / 255.0,
            size=(MODEL_INPUT_SIZE, MODEL_INPUT_SIZE), swapRB=True, crop=False,
        )
        self._net.setInput(blob)
        output = self._net.forward()
        return parse_yolov8_output(
            output, labels=self.labels, image_width=width, image_height=height,
            confidence_threshold=self.confidence_threshold,
        )
