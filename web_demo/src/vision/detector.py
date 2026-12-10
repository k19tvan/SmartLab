"""Full-frame COCO person detection with configurable PyTorch / ONNX checkpoints."""
from __future__ import annotations

import ast
import math
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class PersonBox:
    xyxy: tuple[float, float, float, float]
    confidence: float
    class_id: int = 0


@dataclass(frozen=True)
class Detection:
    boxes: tuple[PersonBox, ...]
    inference_ms: float

    @property
    def raw_count(self) -> int:
        return len(self.boxes)

    def box_records(self) -> list[dict]:
        return [asdict(box) for box in self.boxes]


class PersonDetector:
    def __init__(self, model_path: str = "models/yolov8n.pt", *, conf: float = 0.35,
                 imgsz: int = 640, iou: float = 0.7, device: str = "cpu", threads: int = 4,
                 augment: bool = False):
        if not math.isfinite(conf) or not 0 < conf <= 1:
            raise ValueError("conf must be in (0, 1]")
        if not math.isfinite(iou) or not 0 < iou <= 1:
            raise ValueError("iou must be in (0, 1]")
        if imgsz < 32 or imgsz % 32 or threads < 1:
            raise ValueError("imgsz must be a positive multiple of 32; threads must be positive")
        self.model_path = str(model_path)
        self.conf, self.imgsz, self.iou, self.device = conf, imgsz, iou, device
        self.threads = threads
        self._model = None
        self._onnx = Path(self.model_path).suffix.lower() == ".onnx"
        self._names = None
        self.augment = augment
        if self._onnx and augment:
            raise ValueError("Test-time augmentation requires a .pt checkpoint; ONNX runs a single scale")

    def _load(self):
        if self._model is None:
            # Keep model settings/cache outside source directories, also on shared servers.
            os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(".cache/ultralytics").resolve()))
            os.environ.setdefault("YOLO_AUTOINSTALL", "false")
            import torch
            torch.set_num_threads(min(2, self.threads) if self._onnx else self.threads)
            cv2.setNumThreads(1)
            Path(self.model_path).parent.mkdir(parents=True, exist_ok=True)
            if self._onnx:
                self._load_onnx()
            else:
                from ultralytics import YOLO

                self._model = YOLO(self.model_path, task="detect")
                if self.augment:
                    from ultralytics.nn.modules.head import Detect

                    if type(self._model.model.model[-1]) is not Detect:
                        self._model = None
                        raise ValueError("This checkpoint does not support detection test-time augmentation")
        return self._model

    def _load_onnx(self):
        import onnxruntime as ort

        if self.device != "cpu":
            raise ValueError("This ONNX backend uses CPU; use .pt for GPU inference")
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = ort.InferenceSession(self.model_path, options, providers=["CPUExecutionProvider"])
        shape = session.get_inputs()[0].shape
        if shape != [1, 3, self.imgsz, self.imgsz] or session.get_inputs()[0].type != "tensor(float)":
            raise ValueError("Export ONNX as fixed batch=1 FP32 at the requested --imgsz")
        names = ast.literal_eval(session.get_modelmeta().custom_metadata_map.get("names", "{}"))
        if not names or str(names[0]).lower() != "person":
            raise ValueError("ONNX metadata must identify class 0 as person")
        self._names, self._model = names, session

    def _predict_onnx(self, frame: np.ndarray) -> list:
        import torch
        from ultralytics.data.augment import LetterBox
        from ultralytics.utils.nms import non_max_suppression
        from ultralytics.utils.ops import scale_boxes

        padded = LetterBox(new_shape=(self.imgsz, self.imgsz), auto=False)(image=frame)
        tensor = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255
        output = self._model.run(None, {self._model.get_inputs()[0].name: tensor})[0]
        if output.ndim != 3 or output.shape[1] != 4 + len(self._names):
            raise ValueError("Expected raw YOLOv8 detection ONNX output; use --export-onnx")
        boxes = non_max_suppression(torch.from_numpy(output), conf_thres=self.conf,
                                    iou_thres=self.iou, classes=[0], nc=len(self._names), max_det=300)[0]
        boxes[:, :4] = scale_boxes((self.imgsz, self.imgsz), boxes[:, :4], frame.shape[:2])
        return boxes.tolist()

    def warmup(self) -> None:
        self.detect(np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8))

    def export_onnx(self) -> Path:
        """Export beside the .pt checkpoint, preserving FP32 weights and input size."""
        if Path(self.model_path).suffix != ".pt":
            raise ValueError("ONNX export requires a .pt checkpoint")
        if self.augment:
            raise ValueError("ONNX export does not include test-time augmentation; use --no-augment")
        return Path(self._load().export(format="onnx", imgsz=self.imgsz, device="cpu",
                                       opset=17, dynamic=False, simplify=False))

    def detect(self, frame: np.ndarray) -> Detection:
        if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0:
            raise ValueError("Expected a non-empty uint8 BGR image")
        model = self._load()
        started = time.perf_counter()
        if self._onnx:
            rows = self._predict_onnx(frame)
        else:
            result = model.predict(frame, classes=[0], conf=self.conf, iou=self.iou,
                                   imgsz=self.imgsz, device=self.device, max_det=300,
                                   # Select the accuracy-oriented one-to-many head on YOLO26.
                                   # nms=False selects its faster, different one-to-one head.
                                   nms=True, augment=self.augment, quantize=32,
                                   verbose=False, save=False)[0]
            if str(result.names[0]).lower() != "person":
                raise ValueError("Checkpoint class 0 must be 'person' (COCO-compatible detection model)")
            rows = result.boxes.data.cpu().tolist()
        boxes = []
        # Copying to CPU synchronizes GPU execution before wall-clock timing ends.
        for x1, y1, x2, y2, confidence, class_id in rows:
            if int(class_id) == 0 and confidence >= self.conf:
                boxes.append(PersonBox((x1, y1, x2, y2), confidence))
        return Detection(tuple(boxes), (time.perf_counter() - started) * 1000)


def annotate(frame: np.ndarray, detection: Detection, smoothed_count: float | None = None) -> np.ndarray:
    result = frame.copy()
    for box in detection.boxes:
        x1, y1, x2, y2 = (round(value) for value in box.xyxy)
        cv2.rectangle(result, (x1, y1), (x2, y2), (80, 220, 100), 2)
        cv2.putText(result, f"person {box.confidence:.2f}", (x1, max(18, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 220, 100), 2)
    label = f"People: {detection.raw_count}"
    if smoothed_count is not None:
        label += f" | Median: {smoothed_count:.1f}"
    cv2.putText(result, label, (18, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 5)
    cv2.putText(result, label, (18, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (80, 220, 100), 2)
    return result


if __name__ == "__main__":
    from src.poc import main

    main(aggregate=False)
