# SPDX-License-Identifier: Apache-2.0
"""Editor conversion and persistence through the canonical configuration model."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from threading import RLock
import yaml

from robot.config import (ConfigRepository, ConfigurationError, LED_RING_COLOR_CHOICES,
                          RuntimeConfig, load_document)


class ConfigurationService:
    def __init__(self, repository):
        self.repository = repository if isinstance(repository, ConfigRepository) else ConfigRepository(repository)
        self.path = self.repository.active_path
        self.lock = RLock()

    def read(self):
        document = self.repository.document()
        # Validate schema and types before reflecting data into the UI. Inactive
        # or removed model files must not prevent fixing their paths in the editor.
        config = RuntimeConfig.from_dict(document, base_dir=self.path.parent, check_paths=False)
        return config.to_dict()

    @staticmethod
    def revision(document):
        return hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()

    def prepare_form_update(self, form, *, area=None):
        """Validate and reconstruct a canonical form edit without persistence."""
        with self.lock:
            document = self.read()
            if form.get("revision") != self.revision(document):
                raise ConfigurationError("Configuration changed since this page was loaded. Reload before saving.")
            # Domain pages merge only their own controls. Validate the full
            # result so cross-domain constraints still use startup's rules.
            if area is None:
                groups = editor_sections(document)  # Existing service callers.
            else:
                from robot.web.domains import domain_sections
                groups = domain_sections(document, area)
            allowed = {item["name"] for group in groups for item in group["fields"]}
            if not allowed or set(form) - allowed - {"csrf_token", "revision", "area", "confirm_anonymous_mcp"}:
                raise ConfigurationError("Unexpected fields for this configuration area.")
            edited = deepcopy(document)
            for group in groups:
                for item in group["fields"]:
                    route = item["name"]
                    value = form.get(route, "")
                    try:
                        if item["kind"] == "checkbox":
                            value = value == "on"
                        elif item["kind"] == "number":
                            value = json.loads(value)
                        elif item["kind"] == "structured":
                            value = json.loads(value)
                        elif item["kind"] == "camera_resolution":
                            value = "auto" if value.strip().lower() == "auto" else json.loads(value)
                        elif item["kind"] == "array":
                            value = ([part.strip() for part in value.split(",") if part.strip()]
                                     if route == "expression.local.labels" else json.loads("[" + value + "]"))
                        elif item["nullable"] and not value.strip():
                            value = None
                    except (ValueError, TypeError):
                        if item["kind"] == "structured":
                            message = "enter a structured JSON collection."
                        elif item["kind"] == "camera_resolution":
                            message = "enter auto or a JSON resolution pair such as [640, 480]."
                        else:
                            message = "enter a valid number or comma-separated list."
                        raise ConfigurationError(f"{route}: {message}") from None
                    keys, target = route.split("."), edited
                    for key in keys[:-1]:
                        target = target[key]
                    target[keys[-1]] = value
            candidate = RuntimeConfig.from_dict(edited, base_dir=self.path.parent)
            return PreparedFormUpdate(candidate, candidate.to_dict(), self.revision(document))

    def save_form(self, form, *, area=None):
        with self.lock:
            prepared = self.prepare_form_update(form, area=area)
            self.repository.save(prepared.config)

    def editable_yaml(self):
        """Return the validated active configuration as human-editable YAML."""
        with self.lock:
            config = RuntimeConfig.from_dict(self.repository.document(), base_dir=self.path.parent,
                                             check_paths=False)
            document = config.persistence_document(self.path)
            return yaml.safe_dump(document, default_flow_style=False, allow_unicode=True, sort_keys=False)

    def validate_yaml(self, source):
        try:
            document = yaml.safe_load(source)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            location = (f" at line {mark.line + 1}, column {mark.column + 1}" if mark else "")
            raise ConfigurationError(f"Invalid YAML{location}: {error.problem or 'syntax error'}") from error
        if not isinstance(document, dict):
            raise ConfigurationError("YAML root must be an object.")
        return RuntimeConfig.from_dict(document, base_dir=self.path.parent)

    def save_yaml(self, source, revision):
        with self.lock:
            document = self.read()
            if revision != self.revision(document):
                raise ConfigurationError("Configuration changed since this page was loaded. Reload before saving.")
            self.repository.save(self.validate_yaml(source))


@dataclass(frozen=True)
class PreparedFormUpdate:
    """Validated canonical candidate; preparation deliberately has no writes."""
    config: RuntimeConfig
    document: dict
    base_revision: str

# Presentation hints only. Field structure and validation belong to robot.config.
CHOICES = {"sensors.imu.motion.lateral_axis": ("x", "-x", "y", "-y", "z", "-z"),
           "sensors.imu.motion.forward_axis": ("x", "-x", "y", "-y", "z", "-z"),
           "sensors.ens160.i2c_address": ("0x52", "0x53"),
           "sensors.imu.i2c_address": ("0x68", "0x69"),
           "sensors.environmental.type": ("bme280", "bmp280"),
           "sensors.environmental.provider": ("local", "controller"),
           "sensors.ens160.provider": ("controller",),
           "sensors.imu.provider": ("local", "controller"),
           "hardware_controller.transport": ("serial",),
           "expression.provider": ("local", "aws"),
           "voice.stt.provider": ("local", "cartesia"),
           "tts.provider": ("local", "elevenlabs", "google", "cartesia"),
           "tts.audio_output.player": ("aplay", "pipewire"),
           "tts.elevenlabs.output_format": ("pcm_16000", "pcm_22050", "pcm_24000", "pcm_44100", "pcm_48000"),
           "sensors.environmental.i2c_address": ("0x76", "0x77"),
           "logging.level": ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
           "display.iris_color": ("cyan", "blue", "green", "turquoise", "amber", "violet", "white"),
           "display.base_visual_source": ("manual", "environment", "state"),
           "led_ring.base_color": LED_RING_COLOR_CHOICES,
           "led_ring.imu_animation_color": LED_RING_COLOR_CHOICES,
           "vision.camera_preview.position": ("bottom_right", "bottom_left", "top_right", "top_left"),
           "vision.camera_provider": ("auto", "opencv", "picamera2"),
           "mcp.authentication.mode": ("bearer", "none", "mixed"),
           "mcp.authentication.anonymous_permission_profile": ("standard", "observer")}
HELP = {
    "behavior.environmental": "Environmental reactions use confirmed, hysteretic BMP280/BME280 temperature and ENS160 eCO2/TVOC readings. eCO2 is estimated equivalent CO2, not direct NDIR CO2. These behavior thresholds apply after configuration reload; sensor hardware settings still require restart.",
    "sensors.ens160": "ENS160 telemetry is supplied by the ESP32 controller. stale_after_seconds is the air-quality freshness limit. eCO2 is estimated equivalent CO2 (ppm), not direct NDIR CO2; AQI-UBA is a separate 1–5 scale. Save, then Restart PHOS for hardware changes.",
    "sensors.imu": "Motion source: local reads Raspberry I2C; controller does not open local I2C and awaits supported controller motion updates. stale_after_seconds is this sensor family's freshness limit for either provider; for controller pushes, set it comfortably above the configured controller publication interval. Hardware settings require Restart PHOS. Motion thresholds below are provider-neutral.",
    "sensors.imu.motion": "Priority: impact, shake, sustained tilt, moving, still. Tilt enter/exit thresholds are normalized gravity components in m/s² (4 ≈ 24°, 3 ≈ 18°). Exit must be below enter. Confirmation is seconds. Signed mounting axes map positive acceleration to right/forward; choose distinct axes. Save → Reload configuration applies all motion settings. See installation guide for mounting and diagnostics.",
    "sensors.environmental": "Environment source: local reads Raspberry I2C; controller accepts semantic temperature, pressure and humidity pushes through the configured hardware controller and does not open local I2C. stale_after_seconds is this sensor family's freshness limit for either provider; for controller pushes, set it comfortably above the configured controller publication interval. Save, then Restart PHOS to apply any source change.",
    "web": "Disabled by default. Use the Pi's LAN IP or 0.0.0.0 for trusted LAN access. Restart after changing these settings.",
    "led_ring": "WS2812B semantic feedback. Left/right begin at their physical quarter-ring positions and fill in mirrored directions; back grows in two fronts from bottom_led_index, while forward grows in two fronts from forward_led_index (the physical top). Clockwise means increasing indices rotate clockwise. Fill speed, strengths and mapping apply after Save → Reload configuration. Pin and LED count require Restart PHOS. The ring remains optional and cannot affect PHOS eyes.",
    "behavior": "Timing pairs are minimum, maximum in seconds. IMU reaction strength controls persistent moving/tilt emphasis; tilt gaze uses normalized safe pupil range. Tilt eye asymmetry splits horizontal tilt eye openness equally and mirrors left/right. Shake and impact have separate strengths (impact must be stronger), each with hold then smooth decay. These IMU behavior settings apply after Save → Reload configuration; they do not reopen I2C.",
    "vision": "Tracking uses the local camera. Camera provider defaults to automatic (Picamera2 on Raspberry Pi, OpenCV on workstations); OpenCV webcam capture needs the optional webcam package extra. Camera resolution is independent of display resolution: use auto (recommended) or a manual JSON pair such as [640, 480]. Preview is local to the PHOS display and disabled by default. Camera and tracking changes require Restart PHOS.",
    "object_awareness": "NanoDet object recognition runs locally and only when an authorized observation is requested; it does not create another camera pipeline. The model path is relative to the configuration file unless absolute. All Object Recognition changes require Restart PHOS.",
    "vision.camera_preview": "Preview frames stay in memory and appear only on the PHOS display. Scale is a fraction of display width; maximum FPS is capped at 10. All preview controls apply immediately when Runtime settings are saved and do not recreate PHOS or the Vision pipeline.",
    "vision.detector": "Leave cascade path blank for platform discovery. Minimum size is width, height in pixels.",
    "expression": "Local runs ONNX on the Pi. AWS sends selected face crops to AWS when expressions are enabled. There is no automatic fallback.",
    "expression.local": "Paths are relative to the configuration file. Labels must match model output order; input size is width, height and mean is three channel values.",
    "expression.aws": "Non-secret request policy only. Credentials stay external in the AWS SDK chain; availability is not checked here. Times are seconds; zero session limit means unlimited.",
    "expression.smoothing": "Requires repeated confident observations. Keep neutral disabled until calibrated.",
    "voice.stt": "Local / Vosk is the offline default. Cartesia Ink is opt-in, uses the existing Cartesia credential, and requires restart after saving. PHOS VAD still determines utterance boundaries; batch transcription only is used.",
    "logging": "Blank file means console only. Paths are relative to the configuration file. Enable diagnostics temporarily.",
    "mqtt": "MQTT remains editable when disabled or unavailable. Use the dedicated broker forms in Connectivity. Broker changes apply dynamically; security boundary changes require discovery reapproval.",
}

# Presentation labels and short field guidance supplement the canonical schema;
# they do not introduce configuration defaults or validation rules here.
FIELD_LABELS = {
    "hardware_controller.serial.dtr": "DTR (Data Terminal Ready)",
    "hardware_controller.serial.rts": "RTS (Request to Send)",
}
FIELD_HELP = {
    "hardware_controller.serial.dtr": "Controls the serial DTR signal. On some ESP32 boards, this signal affects reset or boot behavior.",
    "hardware_controller.serial.rts": "Controls the serial RTS signal. On some ESP32 boards, this signal affects reset or boot behavior.",
    "vision.camera_resolution": "Auto is recommended and requests a real-time-friendly camera size. Or enter a manual JSON pair such as [640, 480]. This is independent of display resolution.",
}


def editor_sections(document, prefix=""):
    sections = []
    for name, values in document.items():
        route = f"{prefix}.{name}" if prefix else name
        direct, nested = [], {}
        for key, value in values.items():
            if isinstance(value, dict):
                nested[key] = value
                continue
            field_name = f"{route}.{key}"
            kind = ("camera_resolution" if field_name == "vision.camera_resolution" else "structured" if field_name in {"mqtt.brokers", "physical_context.locations", "physical_context.source_locations"} else "checkbox" if isinstance(value, bool) else "number" if isinstance(value, (float, int))
                    else "array" if isinstance(value, list) else "text")
            direct.append({"name": field_name, "label": FIELD_LABELS.get(field_name, key.replace("_", " ").capitalize()),
                           "kind": kind, "value": (json.dumps(value, ensure_ascii=False) if kind in {"structured", "camera_resolution"} and isinstance(value, (list, dict)) else (", ".join(map(str, value)) if field_name == "expression.local.labels" else json.dumps(value, ensure_ascii=False)[1:-1]) if isinstance(value, list) else value),
                           "nullable": value is None or field_name in {"expression.local.model_path", "object_awareness.model_path", "vision.detector.cascade_path", "logging.file", "expression.aws.region", "tts.local.model_path", "tts.elevenlabs.voice_id", "tts.cartesia.voice_id"},
                           "choices": CHOICES.get(field_name), "help": FIELD_HELP.get(field_name)})
        sections.append({"name": route, "title": route.replace(".", " / ").replace("_", " ").title(),
                         "help": HELP.get(route, ""), "fields": direct})
        sections.extend(editor_sections(nested, route))
    return sections
