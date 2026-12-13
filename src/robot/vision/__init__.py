# SPDX-License-Identifier: Apache-2.0
"""Provider-neutral local vision pipeline for PHOS."""

from .camera import Picamera2CameraProvider
from .camera_factory import (create_camera_provider, is_raspberry_pi,
                             require_camera_provider_dependencies, selected_camera_provider)
from .opencv_camera import OpenCVCameraProvider
from .detector import OpenCVFaceDetector
from .expression import OpenCVExpressionProvider
from .pipeline import (
    VISION_EXPRESSION_STABLE,
    VISION_FACE_LOST,
    VISION_FACE_POSITION,
    CameraSnapshot,
    LatestFrame,
    CapturedFrame,
    VisionPipeline,
    VisionResult,
    VisionStatus,
    crop_face,
    face_position,
    vision_observation,
)
from robot.core.presence import VISION_FACE_OBSERVATION
from .provider import (
    CameraProvider,
    ExpressionObservation,
    ExpressionProvider,
    FaceDetector,
    FacePosition,
    FaceRegion,
    ObservedExpression,
    VisionObservation,
    VisualExpression,
)
from .smoother import ExpressionSmoother
from .nanodet import (NanoDetDetector, NanoDetDetection, NanoDetError,
                      NanoDetInferenceError, NanoDetInvalidFrame, NanoDetModelUnavailable)

__all__ = [
    "CameraProvider",
    "CameraSnapshot",
    "LatestFrame",
    "CapturedFrame",
    "ExpressionObservation",
    "ObservedExpression",
    "ExpressionProvider",
    "ExpressionSmoother",
    "FaceDetector",
    "FacePosition",
    "FaceRegion",
    "VisionObservation",
    "OpenCVExpressionProvider",
    "OpenCVFaceDetector",
    "Picamera2CameraProvider",
    "OpenCVCameraProvider",
    "create_camera_provider",
    "is_raspberry_pi",
    "require_camera_provider_dependencies",
    "selected_camera_provider",
    "VISION_EXPRESSION_STABLE",
    "VISION_FACE_LOST",
    "VISION_FACE_POSITION",
    "VISION_FACE_OBSERVATION",
    "VisionPipeline",
    "VisionResult",
    "VisionStatus",
    "VisualExpression",
    "crop_face",
    "face_position",
    "vision_observation",
    "NanoDetDetector", "NanoDetDetection", "NanoDetError", "NanoDetInferenceError",
    "NanoDetInvalidFrame", "NanoDetModelUnavailable",
]
