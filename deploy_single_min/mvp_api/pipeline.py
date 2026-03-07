from __future__ import annotations

import math
import os
import time
import uuid
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import cv2
import numpy as np
from PIL import Image

from mvp_api.schemas import ClassificationResult, DebugInfo
from mvp_api.storage import ArtifactStore

try:
    import mediapipe as mp
except Exception:  # noqa: BLE001
    mp = None


FEMALE_BODY_CLASSES = ["모래시계형", "하체발달형", "직사각형", "역삼각형", "사과형"]
MALE_BODY_CLASSES = ["사다리꼴", "직사각형", "역삼각형", "삼각형", "타원형"]
FACE_CLASSES = ["타원형", "원형", "사각형", "하트형", "긴형"]
EMOTION_CLASSES = ["중립", "기쁨", "부정", "놀람"]

BODY_BLOCKING_FLAGS = {
    "decode_fail_front",
    "decode_fail_side",
    "no_pose_front",
    "no_pose_side",
    "no_segmentation_front",
    "no_segmentation_side",
    "mediapipe_unavailable",
}
FACE_BLOCKING_FLAGS = {
    "decode_fail_front",
    "no_face_mesh",
    "face_too_small",
    "face_off_angle",
    "severe_blur",
    "mediapipe_unavailable",
}
EMOTION_BLOCKING_FLAGS = set(FACE_BLOCKING_FLAGS)

POSE_CONNECTIONS: set[tuple[int, int]] = set()
if mp is not None:
    POSE_CONNECTIONS = set(mp.solutions.pose.POSE_CONNECTIONS)


@dataclass
class AnalysisArtifacts:
    request_id: str
    body_shape: ClassificationResult
    face_shape: ClassificationResult
    emotion: ClassificationResult
    quality_flags: list[str]
    metrics: dict[str, float]
    debug: DebugInfo


class AnalysisPipeline:
    def __init__(self, artifact_store: ArtifactStore) -> None:
        self.store = artifact_store
        self.mp_available = mp is not None
        self.emotion_neutral_prior = self._read_env_float("EMOTION_NEUTRAL_PRIOR", 0.16)
        self.emotion_neutral_mouth_center = self._read_env_float("EMOTION_NEUTRAL_MOUTH_CENTER", 0.08)
        self.emotion_neutral_mouth_width = self._read_env_float("EMOTION_NEUTRAL_MOUTH_WIDTH", 0.065)
        self.emotion_neutral_smile_width = self._read_env_float("EMOTION_NEUTRAL_SMILE_WIDTH", 0.022)
        self.emotion_surprised_prior = self._read_env_float("EMOTION_SURPRISED_PRIOR", 0.02)
        self.emotion_surprised_mouth_threshold = self._read_env_float("EMOTION_SURPRISED_MOUTH_THRESHOLD", 0.235)
        self.emotion_surprised_mouth_gain = self._read_env_float("EMOTION_SURPRISED_MOUTH_GAIN", 5.0)
        self.emotion_surprised_eye_threshold = self._read_env_float("EMOTION_SURPRISED_EYE_THRESHOLD", 0.033)
        self.emotion_surprised_eye_gain = self._read_env_float("EMOTION_SURPRISED_EYE_GAIN", 24.0)

        self.pose = None
        self.segmentation = None
        self.face_mesh = None
        self.face_detection = None

        if self.mp_available:
            self.pose = mp.solutions.pose.Pose(
                static_image_mode=True,
                model_complexity=1,
                enable_segmentation=False,
                min_detection_confidence=0.4,
            )
            self.segmentation = mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1)
            self.face_mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.4,
            )
            self.face_detection = mp.solutions.face_detection.FaceDetection(
                model_selection=1,
                min_detection_confidence=0.5,
            )

    def analyze(
        self,
        *,
        gender: str,
        height_cm: float,
        weight_kg: float,
        front_bytes: bytes,
        front_filename: str,
        side_bytes: bytes,
        side_filename: str,
        enable_debug: bool,
        persist_artifacts: bool = True,
    ) -> AnalysisArtifacts:
        started = time.perf_counter()
        request_id = uuid.uuid4().hex
        flags: list[str] = []
        metrics: dict[str, float] = {}

        front_image, front_decode_flags = self._decode_image(front_bytes, front_filename, "front")
        side_image, side_decode_flags = self._decode_image(side_bytes, side_filename, "side")
        flags.extend(front_decode_flags)
        flags.extend(side_decode_flags)

        body_result = ClassificationResult()
        face_result = ClassificationResult()
        emotion_result = ClassificationResult()

        front_overlay = front_image.copy() if front_image is not None else None
        side_overlay = side_image.copy() if side_image is not None else None
        face_overlay = front_image.copy() if front_image is not None else None

        pose_front = None
        pose_side = None
        seg_front = None
        seg_side = None
        face_points = None
        face_bbox = None

        if front_image is not None and side_image is not None:
            if self.mp_available:
                rgb_front = cv2.cvtColor(front_image, cv2.COLOR_BGR2RGB)
                rgb_side = cv2.cvtColor(side_image, cv2.COLOR_BGR2RGB)

                pose_front = self._extract_pose(rgb_front, front_image.shape[1], front_image.shape[0], "front", flags)
                pose_side = self._extract_pose(rgb_side, side_image.shape[1], side_image.shape[0], "side", flags)
                seg_front = self._extract_segmentation(rgb_front, "front", flags)
                seg_side = self._extract_segmentation(rgb_side, "side", flags)
                face_points = self._extract_face_mesh(rgb_front, front_image.shape[1], front_image.shape[0], flags)
                if face_points is None:
                    face_points = self._face_mesh_with_crop_retry(rgb_front, front_image.shape[1], front_image.shape[0], flags)

                if face_points is None:
                    flags.append("no_face_mesh")
            else:
                flags.append("mediapipe_unavailable")

            body_features = self._compute_body_features(
                pose_front=pose_front,
                pose_side=pose_side,
                seg_front=seg_front,
                seg_side=seg_side,
                height_cm=height_cm,
                weight_kg=weight_kg,
                flags=flags,
            )
            metrics.update({k: float(v) for k, v in body_features.items() if self._is_metric_key(k)})
            body_result = self._classify_body(gender=gender, features=body_features)

            face_features = self._compute_face_features(face_points, flags)
            metrics.update({k: float(v) for k, v in face_features.items() if self._is_metric_key(k)})
            face_result = self._classify_face(face_features)

            emotion_features = self._compute_emotion_features(face_points, flags)
            metrics.update({k: float(v) for k, v in emotion_features.items() if self._is_metric_key(k)})
            emotion_result = self._classify_emotion(emotion_features)

            quality_face = self._compute_face_quality(front_image, face_points, flags)
            metrics.update(quality_face)
            if quality_face:
                face_features.update({k: v for k, v in quality_face.items() if k in {"yaw", "roll", "blur_var", "face_area_ratio"}})
                emotion_features.update({k: v for k, v in quality_face.items() if k in {"yaw", "roll", "blur_var", "face_area_ratio"}})

            body_result.features = self._sanitize_features(body_result.features)
            face_result.features = self._sanitize_features(face_features)
            emotion_result.features = self._sanitize_features(emotion_features)

            body_result = self._apply_unknown_policy(
                body_result,
                flags,
                blocking_flags=BODY_BLOCKING_FLAGS,
                min_conf=0.46,
                min_margin=0.1,
            )
            face_result = self._apply_unknown_policy(
                face_result,
                flags,
                blocking_flags=FACE_BLOCKING_FLAGS,
                min_conf=0.42,
                min_margin=0.08,
            )
            emotion_result = self._apply_unknown_policy(
                emotion_result,
                flags,
                blocking_flags=EMOTION_BLOCKING_FLAGS,
                min_conf=0.38,
                min_margin=0.06,
            )

            front_overlay = self._build_front_overlay(front_overlay, seg_front, pose_front, face_points)
            side_overlay = self._build_side_overlay(side_overlay, seg_side, pose_side)
            face_bbox = self._face_bbox_from_points(face_points, front_image.shape[1], front_image.shape[0]) if face_points is not None else None
            face_overlay = self._build_face_overlay(face_overlay, face_bbox, emotion_result)

        metrics["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 2)

        log_payload = {
            "request_id": request_id,
            "input_summary": {
                "gender": gender,
                "height_cm": height_cm,
                "weight_kg": weight_kg,
                "front_filename": front_filename,
                "side_filename": side_filename,
            },
            "quality_flags": sorted(set(flags)),
            "results": {
                "body_shape": body_result.model_dump(),
                "face_shape": face_result.model_dump(),
                "emotion": emotion_result.model_dump(),
            },
            "metrics": metrics,
            "raw_landmarks": {
                "pose_front": pose_front.tolist() if pose_front is not None else None,
                "pose_side": pose_side.tolist() if pose_side is not None else None,
                "face_mesh": face_points.tolist() if face_points is not None else None,
            },
        }

        log_path = self.store.save_json(request_id, log_payload) if persist_artifacts else None
        front_path = self.store.save_overlay(request_id, "front", front_overlay) if persist_artifacts and enable_debug else None
        side_path = self.store.save_overlay(request_id, "side", side_overlay) if persist_artifacts and enable_debug else None
        face_path = self.store.save_overlay(request_id, "face", face_overlay) if persist_artifacts and enable_debug else None

        debug = DebugInfo(
            log_path=str(log_path) if log_path else None,
            front_overlay_path=str(front_path) if front_path else None,
            side_overlay_path=str(side_path) if side_path else None,
            face_overlay_path=str(face_path) if face_path else None,
        )

        return AnalysisArtifacts(
            request_id=request_id,
            body_shape=body_result,
            face_shape=face_result,
            emotion=emotion_result,
            quality_flags=sorted(set(flags)),
            metrics=metrics,
            debug=debug,
        )

    def _decode_image(self, image_bytes: bytes, filename: str, label: str) -> tuple[np.ndarray | None, list[str]]:
        flags: list[str] = []
        if self._is_heic(image_bytes, filename):
            flags.append(f"heic_not_supported_{label}")
            return None, flags

        np_buffer = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(np_buffer, cv2.IMREAD_COLOR)
        if image is not None:
            return image, flags

        try:
            pil_image = Image.open(BytesIO(image_bytes)).convert("RGB")
            image_rgb = np.array(pil_image)
            image_bgr = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR)
            flags.append(f"cv2_decode_failed_pil_fallback_{label}")
            return image_bgr, flags
        except Exception:  # noqa: BLE001
            flags.append(f"decode_fail_{label}")
            return None, flags

    @staticmethod
    def _is_heic(image_bytes: bytes, filename: str) -> bool:
        lower = (filename or "").lower()
        if lower.endswith((".heic", ".heif")):
            return True
        header = image_bytes[:64]
        return b"ftypheic" in header or b"ftypheif" in header

    def _extract_pose(self, rgb: np.ndarray, width: int, height: int, label: str, flags: list[str]) -> np.ndarray | None:
        if self.pose is None:
            flags.append(f"no_pose_{label}")
            return None
        result = self.pose.process(rgb)
        if not result.pose_landmarks:
            flags.append(f"no_pose_{label}")
            return None
        points = np.array([[lm.x * width, lm.y * height, lm.visibility] for lm in result.pose_landmarks.landmark], dtype=np.float32)
        return points

    def _extract_segmentation(self, rgb: np.ndarray, label: str, flags: list[str]) -> np.ndarray | None:
        if self.segmentation is None:
            flags.append(f"no_segmentation_{label}")
            return None
        result = self.segmentation.process(rgb)
        mask = getattr(result, "segmentation_mask", None)
        if mask is None:
            flags.append(f"no_segmentation_{label}")
            return None
        return mask.astype(np.float32)

    def _extract_face_mesh(self, rgb_front: np.ndarray, width: int, height: int, flags: list[str]) -> np.ndarray | None:
        if self.face_mesh is None:
            flags.append("no_face_mesh")
            return None
        result = self.face_mesh.process(rgb_front)
        if not result.multi_face_landmarks:
            return None
        points = np.array(
            [[lm.x * width, lm.y * height] for lm in result.multi_face_landmarks[0].landmark],
            dtype=np.float32,
        )
        return points

    def _face_mesh_with_crop_retry(self, rgb_front: np.ndarray, width: int, height: int, flags: list[str]) -> np.ndarray | None:
        if self.face_detection is None or self.face_mesh is None:
            return None
        detect = self.face_detection.process(rgb_front)
        if not detect.detections:
            flags.append("face_detection_retry_failed")
            return None

        best = detect.detections[0]
        bbox = best.location_data.relative_bounding_box
        x1 = max(0, int(bbox.xmin * width))
        y1 = max(0, int(bbox.ymin * height))
        x2 = min(width, int((bbox.xmin + bbox.width) * width))
        y2 = min(height, int((bbox.ymin + bbox.height) * height))

        if x2 <= x1 or y2 <= y1:
            flags.append("face_crop_invalid")
            return None

        crop = rgb_front[y1:y2, x1:x2]
        retry = self.face_mesh.process(crop)
        if not retry.multi_face_landmarks:
            flags.append("face_mesh_retry_failed")
            return None

        points = np.array(
            [
                [
                    x1 + (lm.x * (x2 - x1)),
                    y1 + (lm.y * (y2 - y1)),
                ]
                for lm in retry.multi_face_landmarks[0].landmark
            ],
            dtype=np.float32,
        )
        flags.append("face_mesh_retry_used")
        return points

    def _compute_body_features(
        self,
        *,
        pose_front: np.ndarray | None,
        pose_side: np.ndarray | None,
        seg_front: np.ndarray | None,
        seg_side: np.ndarray | None,
        height_cm: float,
        weight_kg: float,
        flags: list[str],
    ) -> dict[str, float]:
        features: dict[str, float] = {}

        if pose_front is None:
            return features

        shoulder_width = self._dist_from_pose(pose_front, 11, 12)
        hip_width = self._dist_from_pose(pose_front, 23, 24)
        y_shoulder = float((pose_front[11, 1] + pose_front[12, 1]) / 2.0)
        y_hip = float((pose_front[23, 1] + pose_front[24, 1]) / 2.0)
        y_waist = int((y_shoulder + y_hip) * 0.5)

        waist_width = 0.0
        if seg_front is not None:
            waist_width = self._mask_row_width(seg_front, y_waist)
        else:
            flags.append("waist_from_mask_unavailable")

        if waist_width <= 0:
            waist_width = max(hip_width * 0.86, 1.0)
            flags.append("waist_width_fallback")

        abdomen_protrusion = 0.0
        if seg_side is not None and pose_side is not None:
            y_side_shoulder = float((pose_side[11, 1] + pose_side[12, 1]) / 2.0)
            y_side_hip = float((pose_side[23, 1] + pose_side[24, 1]) / 2.0)
            y_abdomen = int((y_side_shoulder + y_side_hip) * 0.58)
            y_chest = int((y_side_shoulder + y_side_hip) * 0.35)
            width_abdomen = self._mask_row_width(seg_side, y_abdomen)
            width_chest = self._mask_row_width(seg_side, y_chest)
            if width_chest > 0:
                abdomen_protrusion = max(0.0, (width_abdomen - width_chest) / width_chest)

        bmi = float(weight_kg / ((height_cm / 100.0) ** 2)) if height_cm > 0 else 0.0

        features["shoulder_width"] = float(shoulder_width)
        features["waist_width"] = float(waist_width)
        features["hip_width"] = float(hip_width)
        features["abdomen_protrusion"] = float(abdomen_protrusion)
        features["bmi"] = float(bmi)

        features["r1_shoulder_hip"] = float(shoulder_width / max(hip_width, 1e-6))
        features["r2_waist_hip"] = float(waist_width / max(hip_width, 1e-6))
        features["r3_waist_shoulder"] = float(waist_width / max(shoulder_width, 1e-6))
        features["r4_abdomen"] = float(abdomen_protrusion)

        return features

    def _classify_body(self, *, gender: str, features: dict[str, float]) -> ClassificationResult:
        if not features:
            classes = FEMALE_BODY_CLASSES if gender.lower() == "female" else MALE_BODY_CLASSES
            return self._fallback_result(classes)

        r1 = features.get("r1_shoulder_hip", 1.0)
        r2 = features.get("r2_waist_hip", 1.0)
        r3 = features.get("r3_waist_shoulder", 1.0)
        bmi = features.get("bmi", 0.0)
        abdomen = features.get("abdomen_protrusion", 0.0)

        gender = gender.lower()
        if gender == "female":
            scores = {k: 0.15 for k in FEMALE_BODY_CLASSES}
            scores["모래시계형"] += self._band_score(abs(r1 - 1.0), center=0.0, width=0.12) + self._band_score(r2, center=0.72, width=0.1)
            scores["하체발달형"] += self._band_score(r1, center=0.9, width=0.12) + self._band_score(r2, center=0.78, width=0.1)
            scores["직사각형"] += self._band_score(r1, center=1.0, width=0.1) + self._band_score(r2, center=0.84, width=0.08)
            scores["역삼각형"] += self._band_score(r1, center=1.15, width=0.13) + self._band_score(r2, center=0.78, width=0.12)
            scores["사과형"] += self._band_score(r2, center=0.93, width=0.11) + self._band_score(abdomen, center=0.12, width=0.12)
            if bmi > 27:
                scores["사과형"] += 0.3
        else:
            scores = {k: 0.15 for k in MALE_BODY_CLASSES}
            scores["사다리꼴"] += self._band_score(r1, center=1.12, width=0.14) + self._band_score(r3, center=0.78, width=0.12)
            scores["직사각형"] += self._band_score(r1, center=1.0, width=0.1) + self._band_score(r3, center=0.86, width=0.1)
            scores["역삼각형"] += self._band_score(r1, center=1.27, width=0.16) + self._band_score(r3, center=0.74, width=0.13)
            scores["삼각형"] += self._band_score(r1, center=0.9, width=0.1) + self._band_score(r2, center=0.92, width=0.1)
            scores["타원형"] += self._band_score(r2, center=0.98, width=0.1) + self._band_score(abdomen, center=0.14, width=0.11)
            if bmi > 27:
                scores["타원형"] += 0.3

        probs = self._normalize_scores(scores)
        top1, top2 = self._top2(probs)
        return ClassificationResult(
            top1=top1,
            top2=top2,
            confidence=round(probs.get(top1, 0.0), 4),
            margin=round(probs.get(top1, 0.0) - probs.get(top2, 0.0), 4),
            probs=probs,
            features={k: round(v, 6) for k, v in features.items()},
        )

    def _compute_face_features(self, points: np.ndarray | None, flags: list[str]) -> dict[str, float]:
        if points is None:
            return {}

        try:
            face_width = self._dist(points[234], points[454])
            face_length = self._dist(points[10], points[152])
            jaw_width = self._dist(points[172], points[397])
            forehead_width = self._dist(points[103], points[332])
            cheek_width = self._dist(points[123], points[352])
            eye_width = self._dist(points[33], points[263])
            yaw_proxy = abs(points[1, 0] - ((points[234, 0] + points[454, 0]) / 2.0)) / max(face_width / 2.0, 1e-6)
            roll_proxy = abs(points[33, 1] - points[263, 1]) / max(eye_width, 1e-6)
        except Exception:  # noqa: BLE001
            flags.append("face_feature_calc_failed")
            return {}

        features = {
            "face_width": float(face_width),
            "face_length": float(face_length),
            "jaw_width": float(jaw_width),
            "forehead_width": float(forehead_width),
            "cheek_width": float(cheek_width),
            "length_width_ratio": float(face_length / max(face_width, 1e-6)),
            "jaw_face_ratio": float(jaw_width / max(face_width, 1e-6)),
            "forehead_jaw_ratio": float(forehead_width / max(jaw_width, 1e-6)),
            "cheek_jaw_ratio": float(cheek_width / max(jaw_width, 1e-6)),
            "yaw": float(yaw_proxy),
            "roll": float(roll_proxy),
        }
        return features

    def _classify_face(self, features: dict[str, float]) -> ClassificationResult:
        if not features:
            return self._fallback_result(FACE_CLASSES)

        lw = features.get("length_width_ratio", 1.2)
        jaw_ratio = features.get("jaw_face_ratio", 0.85)
        forehead_jaw = features.get("forehead_jaw_ratio", 1.0)

        scores = {k: 0.1 for k in FACE_CLASSES}
        scores["타원형"] += self._band_score(lw, center=1.35, width=0.2) + self._band_score(jaw_ratio, center=0.84, width=0.12)
        scores["원형"] += self._band_score(lw, center=1.08, width=0.14) + self._band_score(jaw_ratio, center=0.92, width=0.12)
        scores["사각형"] += self._band_score(lw, center=1.12, width=0.15) + self._band_score(jaw_ratio, center=0.95, width=0.1)
        scores["하트형"] += self._band_score(lw, center=1.25, width=0.2) + self._band_score(forehead_jaw, center=1.14, width=0.15)
        scores["긴형"] += self._band_score(lw, center=1.52, width=0.2) + self._band_score(jaw_ratio, center=0.84, width=0.14)

        probs = self._normalize_scores(scores)
        top1, top2 = self._top2(probs)
        return ClassificationResult(
            top1=top1,
            top2=top2,
            confidence=round(probs.get(top1, 0.0), 4),
            margin=round(probs.get(top1, 0.0) - probs.get(top2, 0.0), 4),
            probs=probs,
            features={k: round(v, 6) for k, v in features.items()},
        )

    def _compute_emotion_features(self, points: np.ndarray | None, flags: list[str]) -> dict[str, float]:
        if points is None:
            return {}

        try:
            mouth_width = self._dist(points[61], points[291])
            mouth_open = self._dist(points[13], points[14])
            eye_open_left = self._dist(points[159], points[145])
            eye_open_right = self._dist(points[386], points[374])
            inner_brow = self._dist(points[107], points[336])
            brow_eye_left = self._dist(points[70], points[159])
            brow_eye_right = self._dist(points[300], points[386])
            mouth_center_y = (points[13, 1] + points[14, 1]) / 2.0
            mouth_corner_y = (points[61, 1] + points[291, 1]) / 2.0
            smile_tilt = (mouth_center_y - mouth_corner_y) / max(mouth_width, 1e-6)
            face_width = self._dist(points[234], points[454])
        except Exception:  # noqa: BLE001
            flags.append("emotion_feature_calc_failed")
            return {}

        features = {
            "mouth_open_ratio": float(mouth_open / max(mouth_width, 1e-6)),
            "smile_tilt": float(smile_tilt),
            "eye_open_ratio": float(((eye_open_left + eye_open_right) / 2.0) / max(face_width, 1e-6)),
            "brow_raise_ratio": float(((brow_eye_left + brow_eye_right) / 2.0) / max(face_width, 1e-6)),
            "inner_brow_ratio": float(inner_brow / max(face_width, 1e-6)),
        }
        return features

    def _classify_emotion(self, features: dict[str, float]) -> ClassificationResult:
        if not features:
            return self._fallback_result(EMOTION_CLASSES)

        mouth_open = features.get("mouth_open_ratio", 0.05)
        smile_tilt = features.get("smile_tilt", 0.0)
        eye_open = features.get("eye_open_ratio", 0.02)
        brow_raise = features.get("brow_raise_ratio", 0.03)
        inner_brow = features.get("inner_brow_ratio", 0.1)

        scores = {k: 0.05 for k in EMOTION_CLASSES}
        scores["중립"] += max(0.0, self.emotion_neutral_prior)
        scores["놀람"] = max(0.0, self.emotion_surprised_prior)

        # 4-class heuristic (중립/기쁨/부정/놀람):
        # 부정은 기존 sad + angry 점수를 합산해 계산한다.
        scores["기쁨"] += max(0.0, smile_tilt * 6.2) + self._band_score(mouth_open, center=0.12, width=0.08)
        scores["놀람"] += (
            max(0.0, (mouth_open - self.emotion_surprised_mouth_threshold) * self.emotion_surprised_mouth_gain)
            + max(0.0, (eye_open - self.emotion_surprised_eye_threshold) * self.emotion_surprised_eye_gain)
            + max(0.0, (0.012 - smile_tilt) * 6.0)
        )
        negative_angry = max(0.0, (0.095 - inner_brow) * 25.0) + max(0.0, (0.014 - smile_tilt) * 12.0)
        negative_sad = max(0.0, (0.015 - smile_tilt) * 8.0) + max(0.0, (0.03 - brow_raise) * 30.0)
        scores["부정"] += negative_angry + negative_sad
        scores["중립"] += self._band_score(
            mouth_open,
            center=self.emotion_neutral_mouth_center,
            width=self.emotion_neutral_mouth_width,
        ) + self._band_score(smile_tilt, center=0.0, width=self.emotion_neutral_smile_width)

        probs = self._normalize_scores(scores)
        top1, top2 = self._top2(probs)
        return ClassificationResult(
            top1=top1,
            top2=top2,
            confidence=round(probs.get(top1, 0.0), 4),
            margin=round(probs.get(top1, 0.0) - probs.get(top2, 0.0), 4),
            probs=probs,
            features={k: round(v, 6) for k, v in features.items()},
        )

    def _compute_face_quality(self, front_image: np.ndarray, points: np.ndarray | None, flags: list[str]) -> dict[str, float]:
        if points is None:
            return {}

        h, w = front_image.shape[:2]
        x1, y1, x2, y2 = self._face_bbox_from_points(points, w, h)
        face_w = max(0, x2 - x1)
        face_h = max(0, y2 - y1)
        area_ratio = (face_w * face_h) / max(float(w * h), 1e-6)

        if area_ratio < 0.045:
            flags.append("face_too_small")

        face_crop = front_image[y1:y2, x1:x2] if x2 > x1 and y2 > y1 else None
        blur_var = 0.0
        if face_crop is not None and face_crop.size > 0:
            blur_var = float(cv2.Laplacian(cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        if blur_var < 45:
            flags.append("severe_blur")

        yaw = abs(points[1, 0] - ((points[234, 0] + points[454, 0]) / 2.0)) / max((points[454, 0] - points[234, 0]) / 2.0, 1e-6)
        roll = abs(points[33, 1] - points[263, 1]) / max(abs(points[33, 0] - points[263, 0]), 1e-6)

        if yaw > 0.24 or roll > 0.2:
            flags.append("face_off_angle")

        return {
            "face_area_ratio": round(float(area_ratio), 6),
            "blur_var": round(float(blur_var), 4),
            "yaw": round(float(yaw), 6),
            "roll": round(float(roll), 6),
        }

    def _build_front_overlay(
        self,
        image: np.ndarray | None,
        seg_mask: np.ndarray | None,
        pose_points: np.ndarray | None,
        face_points: np.ndarray | None,
    ) -> np.ndarray | None:
        if image is None:
            return None
        overlay = image.copy()

        if seg_mask is not None:
            binary = (seg_mask > 0.5).astype(np.uint8)
            tint = np.zeros_like(overlay)
            tint[:, :, 1] = 170
            overlay = np.where(binary[:, :, None].astype(bool), cv2.addWeighted(overlay, 0.75, tint, 0.25, 0), overlay)

        if pose_points is not None and len(pose_points) >= 33:
            self._draw_pose(overlay, pose_points)

        if face_points is not None:
            for point in face_points[::8]:
                cv2.circle(overlay, (int(point[0]), int(point[1])), 1, (255, 255, 0), -1)

        return overlay

    def _build_side_overlay(
        self,
        image: np.ndarray | None,
        seg_mask: np.ndarray | None,
        pose_points: np.ndarray | None,
    ) -> np.ndarray | None:
        if image is None:
            return None
        overlay = image.copy()

        if seg_mask is not None:
            binary = (seg_mask > 0.5).astype(np.uint8)
            tint = np.zeros_like(overlay)
            tint[:, :, 2] = 180
            overlay = np.where(binary[:, :, None].astype(bool), cv2.addWeighted(overlay, 0.75, tint, 0.25, 0), overlay)

        if pose_points is not None and len(pose_points) >= 33:
            self._draw_pose(overlay, pose_points)

        return overlay

    def _build_face_overlay(
        self,
        image: np.ndarray | None,
        bbox: tuple[int, int, int, int] | None,
        emotion: ClassificationResult,
    ) -> np.ndarray | None:
        if image is None:
            return None

        overlay = image.copy()
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            cv2.rectangle(overlay, (x1, y1), (x2, y2), (0, 255, 255), 2)

        label = f"감정={emotion.top1} conf={emotion.confidence:.2f}"
        cv2.putText(overlay, label, (20, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (20, 220, 20), 2, cv2.LINE_AA)
        return overlay

    def _draw_pose(self, image: np.ndarray, pose_points: np.ndarray) -> None:
        for a, b in POSE_CONNECTIONS:
            pt_a = pose_points[a]
            pt_b = pose_points[b]
            cv2.line(image, (int(pt_a[0]), int(pt_a[1])), (int(pt_b[0]), int(pt_b[1])), (70, 170, 255), 1)

        for point in pose_points:
            cv2.circle(image, (int(point[0]), int(point[1])), 2, (0, 220, 50), -1)

    @staticmethod
    def _dist(a: np.ndarray, b: np.ndarray) -> float:
        return float(math.hypot(float(a[0] - b[0]), float(a[1] - b[1])))

    def _dist_from_pose(self, pose: np.ndarray, idx_a: int, idx_b: int) -> float:
        return self._dist(pose[idx_a, :2], pose[idx_b, :2])

    @staticmethod
    def _mask_row_width(mask: np.ndarray, y: int) -> float:
        h, w = mask.shape[:2]
        y = int(np.clip(y, 0, h - 1))
        row = mask[y] > 0.5
        xs = np.where(row)[0]
        if xs.size == 0:
            return 0.0
        return float(xs[-1] - xs[0])

    @staticmethod
    def _band_score(value: float, center: float, width: float) -> float:
        if width <= 0:
            return 0.0
        z = (value - center) / width
        return float(math.exp(-(z * z)))

    @staticmethod
    def _normalize_scores(scores: dict[str, float]) -> dict[str, float]:
        clipped = {k: max(0.0, float(v)) for k, v in scores.items()}
        total = sum(clipped.values())
        if total <= 1e-9:
            uniform = 1.0 / max(len(clipped), 1)
            return {k: round(uniform, 6) for k in clipped}
        return {k: round(v / total, 6) for k, v in clipped.items()}

    @staticmethod
    def _top2(probs: dict[str, float]) -> tuple[str, str]:
        ranked = sorted(probs.items(), key=lambda x: x[1], reverse=True)
        if not ranked:
            return "미분류", "미분류"
        if len(ranked) == 1:
            return ranked[0][0], ranked[0][0]
        return ranked[0][0], ranked[1][0]

    @staticmethod
    def _apply_unknown_policy(
        result: ClassificationResult,
        flags: list[str],
        *,
        blocking_flags: set[str],
        min_conf: float,
        min_margin: float,
    ) -> ClassificationResult:
        _ = flags
        _ = blocking_flags
        _ = min_conf
        _ = min_margin
        # Threshold tuning is pending, so keep top1/top2 as-is for now.
        return result

    def _fallback_result(self, classes: list[str]) -> ClassificationResult:
        if not classes:
            return ClassificationResult()
        uniform = round(1.0 / len(classes), 6)
        probs = {name: uniform for name in classes}
        top1, top2 = self._top2(probs)
        return ClassificationResult(
            top1=top1,
            top2=top2,
            confidence=round(probs.get(top1, 0.0), 4),
            margin=round(probs.get(top1, 0.0) - probs.get(top2, 0.0), 4),
            probs=probs,
            features={},
        )

    @staticmethod
    def _sanitize_features(features: dict[str, float]) -> dict[str, float]:
        sanitized: dict[str, float] = {}
        for key, value in features.items():
            if isinstance(value, (float, int)) and math.isfinite(float(value)):
                sanitized[key] = round(float(value), 6)
        return sanitized

    @staticmethod
    def _is_metric_key(key: str) -> bool:
        return key.endswith("_ratio") or key in {"bmi", "r1_shoulder_hip", "r2_waist_hip", "r3_waist_shoulder", "r4_abdomen", "yaw", "roll", "blur_var", "face_area_ratio"}

    @staticmethod
    def _face_bbox_from_points(points: np.ndarray, width: int, height: int) -> tuple[int, int, int, int]:
        x1 = int(np.clip(np.min(points[:, 0]) - 10, 0, width - 1))
        y1 = int(np.clip(np.min(points[:, 1]) - 10, 0, height - 1))
        x2 = int(np.clip(np.max(points[:, 0]) + 10, 0, width - 1))
        y2 = int(np.clip(np.max(points[:, 1]) + 10, 0, height - 1))
        return x1, y1, x2, y2

    @staticmethod
    def _read_env_float(name: str, default: float) -> float:
        raw = os.getenv(name)
        if raw is None:
            return default
        try:
            return float(raw.strip())
        except ValueError:
            return default
