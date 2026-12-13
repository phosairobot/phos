# SPDX-License-Identifier: Apache-2.0
"""Canonical, secret-free PHOS settings. No hardware, SDK or CLI dependencies."""
from __future__ import annotations

import ipaddress
import logging
import math
import os
import tempfile
import time
import sys
import copy
import yaml
from importlib import resources
from dataclasses import asdict, dataclass, fields, field
from pathlib import Path
from typing import Optional, Tuple

from robot.iris_colors import IrisColorResolver
from robot.semantics import VisualSource

logger = logging.getLogger(__name__)

# Source checkouts use the one canonical document. Wheels install that same
# source file as data; no independent defaults are maintained in the package.
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "phos.yaml"
if not DEFAULT_CONFIG_PATH.is_file():
    DEFAULT_CONFIG_PATH = Path(sys.prefix) / "share" / "phos" / "config" / "phos.yaml"

# Real-time-friendly target used when vision.camera_resolution is "auto".
_AUTO_CAMERA_RESOLUTION = (640, 480)


# Logical RGB values sent by PHOS.  The WS2812B adapter owns conversion to its
# GRB wire format, so these values must never be rearranged for a particular
# ring.  Keep this separate from the display-only iris theme palette.
LED_RING_COLOR_RGB = {
    "green": (0, 255, 64),
    "red": (255, 26, 26),
    "yellow": (255, 212, 0),
    "blue": (0, 123, 255),
    "violet": (160, 32, 240),
    "white": (255, 255, 255),
    "cyan": (0, 229, 255),
    "turquoise": (0, 255, 200),
    "orange": (255, 122, 0),
    "magenta": (255, 0, 200),
}
LED_RING_COLOR_CHOICES = tuple(LED_RING_COLOR_RGB)


class ConfigurationError(ValueError):
    """Invalid settings, reported before any subsystem is constructed."""


def atomic_write_text(path: Path, content: str) -> None:
    """Durably replace *path* with already-serialized UTF-8 text.

    The temporary file is created beside the target so ``os.replace`` remains
    atomic on the target filesystem.  Serialization and validation deliberately
    remain outside this helper.
    """
    path = Path(path).resolve()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects ambiguous duplicate mapping keys."""


def _construct_unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ConfigurationError(f"Duplicate configuration key: {key}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
                                 _construct_unique_mapping)


def _spatial_revisions(physical_context: dict) -> tuple[int, dict[tuple[str, str], dict]]:
    """Validate internal, bounded assignment epochs; legacy YAML starts at zero."""
    metadata = physical_context.get("_evidence_revisions")
    assignments = physical_context.get("source_locations", ())
    if (not isinstance(assignments, (list, tuple)) or any(
            not isinstance(item, dict) or not isinstance(item.get("provider_id"), str)
            or not isinstance(item.get("source_key"), str) for item in assignments)):
        raise ConfigurationError("physical_context invalid source assignments")
    active = {(item["provider_id"], item["source_key"]) for item in assignments}
    if metadata is None:
        return 0, {key: {"revision": 0, "not_before_ns": 0} for key in active}
    if (not isinstance(metadata, dict) or set(metadata) != {"counter", "sources"}
            or type(metadata["counter"]) is not int or not 0 <= metadata["counter"] < 2**63
            or not isinstance(metadata["sources"], dict) or len(metadata["sources"]) > 256):
        raise ConfigurationError("physical_context invalid evidence revisions")
    revisions = {}
    for selector, value in metadata["sources"].items():
        if (not isinstance(selector, str) or "/" not in selector
                or not isinstance(value, list) or len(value) != 2
                or type(value[0]) is not int or not 0 <= value[0] <= metadata["counter"]
                or type(value[1]) is not int or value[1] < 0):
            raise ConfigurationError("physical_context invalid evidence revision source")
        key = tuple(selector.split("/", 1))
        if key in revisions or key not in active:
            raise ConfigurationError("physical_context evidence revisions do not match assignments")
        revisions[key] = {"revision": value[0], "not_before_ns": value[1]}
    if set(revisions) != active:
        raise ConfigurationError("physical_context evidence revisions do not match assignments")
    return metadata["counter"], revisions


def _next_spatial_revisions(previous: dict | None, current: dict) -> dict:
    previous_context = previous.get("physical_context", {}) if previous else {}
    counter, old = _spatial_revisions(previous_context)
    legacy_unversioned = bool(previous and previous_context.get("_evidence_revisions") is None)
    old_locations = {(item["provider_id"], item["source_key"]): item["location_id"]
                     for item in previous_context.get("source_locations", ())}
    revisions = {}
    for item in current["source_locations"]:
        key = item["provider_id"], item["source_key"]
        if not legacy_unversioned and old_locations.get(key) == item["location_id"]:
            revision, not_before_ns = old[key]["revision"], old[key]["not_before_ns"]
        else:
            if counter == 2**63 - 1:
                raise ConfigurationError("physical_context evidence revision exhausted")
            counter += 1
            revision = counter
            not_before_ns = time.time_ns()
        revisions[f"{key[0]}/{key[1]}"] = [revision, not_before_ns]
    return {"counter": counter, "sources": revisions}


class ConfigRepository:
    """One active YAML configuration source and its validation/persistence boundary."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._active_path = (self.discover_active_path() if path is None else Path(path).resolve())
        self._format = self._format_for_path(self._active_path)

    @staticmethod
    def discover_active_path() -> Path:
        """Choose one default source, without merging or later rediscovery."""
        return DEFAULT_CONFIG_PATH.resolve()

    @staticmethod
    def _format_for_path(path: Path) -> str:
        formats = {".yaml": "yaml", ".yml": "yaml"}
        try:
            return formats[path.suffix.lower()]
        except KeyError as error:
            raise ConfigurationError(
                f"Unsupported configuration file extension: {path.suffix or '<none>'}; "
                "expected a YAML file (.yaml or .yml); JSON configuration is no longer supported"
            ) from error

    @property
    def active_path(self) -> Path: return self._active_path

    @property
    def format(self) -> str: return self._format

    def document(self) -> dict:
        return load_document(self._active_path)

    def load(self, document=None, *, overrides=None) -> "RuntimeConfig":
        from robot.services.request_timing import stage
        with stage("config_repository_load"):
            if document is None:
                with stage("config_document_load"):
                    document = self.document()
            with stage("config_validation"):
                return RuntimeConfig.from_dict(document, base_dir=self._active_path.parent,
                                               overrides=overrides)

    def save(self, config: "RuntimeConfig") -> None:
        document = config.persistence_document(self._active_path)
        previous = load_document(self._active_path) if self._active_path.exists() else None
        spatial_revisions = _next_spatial_revisions(previous, document["physical_context"])
        if spatial_revisions["counter"] or spatial_revisions["sources"]:
            document["physical_context"]["_evidence_revisions"] = spatial_revisions
        content = yaml.safe_dump(document,
                                 default_flow_style=False, allow_unicode=True, sort_keys=False)
        if not content.endswith("\n"):
            content += "\n"
        atomic_write_text(self._active_path, content)


def _keys(value, expected, location):
    if not isinstance(value, dict):
        raise ConfigurationError(f"{location} must be an object")
    missing, unknown = set(expected) - value.keys(), value.keys() - set(expected)
    if missing:
        raise ConfigurationError(f"{location}: missing fields: {', '.join(sorted(missing))}")
    if unknown:
        raise ConfigurationError(f"{location}: unknown fields: {', '.join(sorted(unknown))}; secrets are not supported")


def load_document(path: Path = DEFAULT_CONFIG_PATH) -> dict:
    """Read a YAML configuration document and apply explicit schema evolution."""
    try:
        path = Path(path).resolve()
        if path.suffix.lower() not in {".yaml", ".yml"}:
            raise ConfigurationError(
                f"Unsupported configuration file extension: {path.suffix or '<none>'}; "
                "expected a YAML file (.yaml or .yml); JSON configuration is no longer supported"
            )
        from robot.services.request_timing import stage
        with stage("yaml_file_read"):
            content = path.read_text(encoding="utf-8")
        with stage("yaml_parse"):
            document = yaml.load(content, Loader=_UniqueKeyLoader)
        if not isinstance(document, dict):
            raise ConfigurationError(f"{path}: YAML root must be an object")
        if isinstance(document, dict):
            document.setdefault("object_awareness", {"enabled": False, "model_path": None,
                                                       "confidence": .35, "max_detections": 5,
                                                       "timeout_seconds": 2.0})
        # Explicit schema evolution only: no general missing-key permissiveness.
        if path != DEFAULT_CONFIG_PATH.resolve():
            evolving_sections = ("presence", "attention", "expression_reactions", "startup", "touch", "voice", "tts")
            missing_sections = tuple(section for section in evolving_sections if section not in document)
            voice_document = document.get("voice")
            needs_voice_defaults = (isinstance(voice_document, dict)
                                    and ("processing" not in voice_document
                                         or not isinstance(voice_document.get("input"), dict)
                                         or "device_index" not in voice_document.get("input", {})
                                         or not isinstance(voice_document.get("vad"), dict)
                                         or "pre_roll_ms" not in voice_document.get("vad", {})
                                         or not isinstance(voice_document.get("debug"), dict)
                                         or "dump_utterance_wav" not in voice_document.get("debug", {})
                                         or "utterance_wav_path" not in voice_document.get("debug", {})
                                         or not isinstance(voice_document.get("stt"), dict)
                                         or "provider" not in voice_document.get("stt", {})
                                         or not isinstance(voice_document.get("stt", {}).get("cartesia"), dict)))
            vision_document = document.get("vision")
            if isinstance(vision_document, dict):
                # Existing workstation and Raspberry Pi configurations select
                # their provider automatically without rewriting their files.
                vision_document.setdefault("camera_provider", "auto")
            tts_document = document.get("tts")
            needs_tts_audio_defaults = (isinstance(tts_document, dict)
                                        and (not isinstance(tts_document.get("audio_output"), dict)
                                             or not isinstance(tts_document.get("audio_output", {}).get("debug"), dict)
                                             or "retain_final_wav" not in tts_document.get("audio_output", {}).get("debug", {})
                                             or not isinstance(tts_document.get("audio_output", {}).get("retry"), dict)
                                             or "max_attempts" not in tts_document.get("audio_output", {}).get("retry", {})
                                             or "delay_ms" not in tts_document.get("audio_output", {}).get("retry", {})
                                             or not isinstance(tts_document.get("elevenlabs"), dict)
                                             or "voice_id" not in tts_document.get("elevenlabs", {})
                                             or "model_id" not in tts_document.get("elevenlabs", {})
                                             or "output_format" not in tts_document.get("elevenlabs", {})
                                             or not isinstance(tts_document.get("cartesia"), dict)
                                             or "voice_id" not in tts_document.get("cartesia", {})
                                             or "model_id" not in tts_document.get("cartesia", {})
                                             or "sample_rate" not in tts_document.get("cartesia", {})
                                             or "speed" not in tts_document.get("cartesia", {})
                                             or "volume" not in tts_document.get("cartesia", {})))
            # A complete explicit config is self-contained; do not consult a
            # separate default document merely to validate it.
            default = (load_document(DEFAULT_CONFIG_PATH)
                       if missing_sections or needs_voice_defaults or needs_tts_audio_defaults else None)
            for section in missing_sections:
                if section not in document:
                    document[section] = copy.deepcopy(default[section])
                    if section == "startup":
                        # Existing configurations did not opt in to an audio asset;
                        # retain their hardware-independent startup behavior.
                        document[section]["ready_sound"]["enabled"] = False
                        document[section]["ready_sound"]["file"] = None
            if isinstance(document.get("voice"), dict) and default is not None:
                voice = document["voice"]
                voice.setdefault("processing", copy.deepcopy(default["voice"]["processing"]))
                voice.setdefault("input", copy.deepcopy(default["voice"]["input"]))
                voice["input"].setdefault("device_index", None)
                voice.setdefault("vad", copy.deepcopy(default["voice"]["vad"]))
                voice["vad"].setdefault("pre_roll_ms", default["voice"]["vad"]["pre_roll_ms"])
                voice.setdefault("debug", copy.deepcopy(default["voice"]["debug"]))
                voice["debug"].setdefault("dump_utterance_wav", default["voice"]["debug"]["dump_utterance_wav"])
                voice["debug"].setdefault("utterance_wav_path", default["voice"]["debug"]["utterance_wav_path"])
                voice.setdefault("stt", copy.deepcopy(default["voice"]["stt"]))
                voice["stt"].setdefault("provider", "local")
                voice["stt"].setdefault("cartesia", copy.deepcopy(default["voice"]["stt"]["cartesia"]))
                for key, value in default["voice"]["stt"]["cartesia"].items():
                    voice["stt"]["cartesia"].setdefault(key, copy.deepcopy(value))
            if isinstance(document.get("tts"), dict) and default is not None:
                document["tts"].setdefault("elevenlabs", copy.deepcopy(default["tts"]["elevenlabs"]))
                for key, value in default["tts"]["elevenlabs"].items():
                    document["tts"]["elevenlabs"].setdefault(key, copy.deepcopy(value))
                document["tts"].setdefault("cartesia", copy.deepcopy(default["tts"]["cartesia"]))
                for key, value in default["tts"]["cartesia"].items():
                    document["tts"]["cartesia"].setdefault(key, copy.deepcopy(value))
                audio_output = document["tts"].get("audio_output")
                if isinstance(audio_output, dict):
                    audio_output.setdefault("debug", copy.deepcopy(default["tts"]["audio_output"]["debug"]))
                    audio_output["debug"].setdefault("retain_final_wav", default["tts"]["audio_output"]["debug"]["retain_final_wav"])
                    audio_output.setdefault("retry", copy.deepcopy(default["tts"]["audio_output"]["retry"]))
                    audio_output["retry"].setdefault("max_attempts", default["tts"]["audio_output"]["retry"]["max_attempts"])
                    audio_output["retry"].setdefault("delay_ms", default["tts"]["audio_output"]["retry"]["delay_ms"])
            startup = document.get("startup")
            default_startup = default["startup"] if default is not None else None
            if isinstance(startup, dict) and default_startup is not None:
                for section in ("splash", "ready_sound"):
                    value = startup.get(section)
                    if isinstance(value, dict):
                        for key, default_value in default_startup[section].items():
                            value.setdefault(key, copy.deepcopy(default_value))
        return document
    except yaml.YAMLError as error:
        raise ConfigurationError(f"{path}: invalid YAML") from error
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(f"Cannot read configuration file: {path} ({type(error).__name__})") from error


@dataclass(frozen=True, init=False)
class CloudExpressionConfig:
    region: Optional[str]
    cooldown_seconds: float
    stable_seconds: float
    cache_ttl_seconds: float
    refresh_seconds: float
    max_requests_per_minute: float
    max_requests_per_session: int
    change_threshold: float
    minimum_face_confidence: float
    retry_initial_seconds: float
    retry_max_seconds: float
    connect_timeout_seconds: float
    read_timeout_seconds: float

    def __init__(self, **overrides) -> None:
        values = ConfigRepository().document()["expression"]["aws"]
        values.update(overrides)
        self._assign(values)

    def _assign(self, values) -> None:
        names = {f.name for f in fields(self)}
        _keys(values, names, "expression.aws")
        for name, value in values.items():
            object.__setattr__(self, name, value)
        self.__post_init__()

    @classmethod
    def from_dict(cls, values) -> CloudExpressionConfig:
        result = object.__new__(cls)
        result._assign(values)
        return result

    def __post_init__(self) -> None:
        for name in ("cooldown_seconds", "stable_seconds", "cache_ttl_seconds", "refresh_seconds", "max_requests_per_minute",
                     "retry_initial_seconds", "retry_max_seconds", "connect_timeout_seconds",
                     "read_timeout_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        for name in ("change_threshold", "minimum_face_confidence"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be between zero and one")
        if type(self.max_requests_per_session) is not int or self.max_requests_per_session < 0:
            raise ValueError("max_requests_per_session must be a nonnegative integer")
        if self.refresh_seconds >= self.cache_ttl_seconds:
            raise ValueError("refresh_seconds must be less than cache_ttl_seconds")
        if self.retry_max_seconds < self.retry_initial_seconds:
            raise ValueError("retry_max_seconds must be at least retry_initial_seconds")
        if self.region is not None and (not isinstance(self.region, str) or not self.region.strip()):
            raise ValueError("region must be a nonempty string or null")


# The section structure maps to the existing typed RuntimeConfig surface. Values
# Values live only in phos.yaml; this mapping is schema, not a second set of defaults.
_SCHEMA = {
    "physical_context": {"locations": "physical_context_locations", "source_locations": "physical_context_source_locations"},
    "mqtt": {"enabled": "mqtt_enabled", "brokers": "mqtt_brokers"},
    "esphome": {"enabled": "esphome_enabled", "devices": "esphome_devices"},
    "simulation": {"enabled": "simulation_enabled", "scenario_file": "simulation_scenario_file"},
    "web": {"enabled": "web_enabled", "host": "web_host", "port": "web_port"},
    "mcp": {"enabled": "mcp_enabled", "host": "mcp_host", "port": "mcp_port", "path": "mcp_path",
            "authentication": {"mode": "mcp_authentication_mode", "anonymous_permission_profile": "mcp_anonymous_permission_profile"}},
    "agents": "agent_registry",
    "appearance": {"config_file": "appearance_catalog_file", "mode": "appearance_mode",
                   "global_skin_id": "global_skin_id",
                   "anonymous_mcp_use_default_agent_skin": "anonymous_mcp_use_default_agent_skin",
                   "presentation_owner": {"agent_id": "presentation_owner_agent_id"}},
    "display": {"width": "display_width", "height": "display_height", "fps": "display_fps",
                "backend": "display_backend", "fullscreen": "fullscreen", "transition_seconds": "display_transition_seconds",
                "iris_color": "iris_color", "eye_shape": "eye_shape", "base_visual_source": "base_visual_source",
                "environment_overlays_enabled": "environment_overlays_enabled",
                "backgrounds": {"enabled": "backgrounds_enabled", "idle": "background_idle",
                    "listening": "background_listening", "thinking": "background_thinking",
                    "speaking": "background_speaking", "sleeping": "background_sleeping", "error": "background_error",
                    "max_upload_bytes": "background_max_upload_bytes"},
                "eye_safe_layer": {"enabled": "eye_safe_layer_enabled", "mode": "eye_safe_layer_mode"},
                "state_effects": {"enabled": "state_effects_enabled", "preset": "state_effects_preset",
                    "palette": "state_effects_palette",
                    "reduce_motion": "state_effects_reduce_motion"}},
    "led_ring": {"enabled": "led_ring_enabled", "led_count": "led_ring_led_count",
                 "gpio_pin": "led_ring_gpio_pin", "brightness": "led_ring_brightness",
                 "base_color": "led_ring_base_color", "follow_visual_state": "led_ring_follow_visual_state",
                 "update_rate_hz": "led_ring_update_rate_hz", "imu_reactions_enabled": "led_ring_imu_reactions_enabled",
                 "directional_strength": "led_ring_directional_strength", "directional_sector_size": "led_ring_directional_sector_size",
                 "shake_strength": "led_ring_shake_strength", "impact_strength": "led_ring_impact_strength",
                 "imu_animation_color": "led_ring_imu_animation_color",
                 "directional_animation_speed": "led_ring_directional_animation_speed",
                 "bottom_led_index": "led_ring_bottom_led_index", "forward_led_index": "led_ring_forward_led_index", "clockwise": "led_ring_clockwise"},
    "presence": {"led_reactions": {"enabled": "presence_led_reactions_enabled", "entered": {"duration_ms": "presence_led_entered_duration_ms", "direction": "presence_led_entered_direction"}, "left": {"duration_ms": "presence_led_left_duration_ms", "direction": "presence_led_left_direction"}}},
    "attention": {"lost_hold_ms": "attention_lost_hold_ms"},
    "interaction": {"enabled": "interaction_enabled", "execution_enabled": "interaction_execution_enabled",
                    "response_tts_enabled": "interaction_response_tts_enabled",
                    "resolver": "interaction_resolver",
                    "default_language": "interaction_default_language",
                    "supported_languages": "interaction_supported_languages"},
    "voice": {"enabled": "voice_enabled", "input": {"device": "voice_input_device", "device_index": "voice_input_device_index", "sample_rate": "voice_capture_sample_rate", "channels": "voice_channels", "chunk_ms": "voice_chunk_ms"}, "processing": {"sample_rate": "voice_processing_sample_rate"}, "vad": {"speech_start_ms": "voice_speech_start_ms", "silence_end_ms": "voice_silence_end_ms", "min_utterance_ms": "voice_min_utterance_ms", "max_utterance_ms": "voice_max_utterance_ms", "pre_roll_ms": "voice_pre_roll_ms", "threshold": "voice_vad_threshold"}, "debug": {"dump_utterance_wav": "voice_debug_dump_utterance_wav", "utterance_wav_path": "voice_debug_utterance_wav_path"}, "stt": {"provider": "voice_stt_provider", "model_path": "voice_stt_model_path", "language": "voice_stt_language", "cartesia": {"model_id": "voice_stt_cartesia_model_id", "language": "voice_stt_cartesia_language", "sample_rate": "voice_stt_cartesia_sample_rate"}}},
    "tts": {"enabled": "tts_enabled", "provider": "tts_provider", "local": {"engine": "tts_local_engine", "executable": "tts_local_executable", "model_path": "tts_local_model_path", "speaker_id": "tts_local_speaker_id"}, "elevenlabs": {"voice_id": "tts_elevenlabs_voice_id", "model_id": "tts_elevenlabs_model_id", "output_format": "tts_elevenlabs_output_format"}, "cartesia": {"voice_id": "tts_cartesia_voice_id", "model_id": "tts_cartesia_model_id", "sample_rate": "tts_cartesia_sample_rate", "speed": "tts_cartesia_speed", "volume": "tts_cartesia_volume"}, "audio_output": {"player": "tts_audio_output_player", "device": "tts_audio_output_device", "sample_rate": "tts_audio_output_sample_rate", "channels": "tts_audio_output_channels", "sample_width": "tts_audio_output_sample_width", "preroll_ms": "tts_audio_output_preroll_ms", "retry": {"max_attempts": "tts_audio_output_retry_max_attempts", "delay_ms": "tts_audio_output_retry_delay_ms"}, "debug": {"retain_final_wav": "tts_audio_output_debug_retain_final_wav"}}},
    "touch": {"enabled": "touch_enabled", "tap": {"max_duration_ms": "touch_tap_max_duration_ms", "max_movement_px": "touch_tap_max_movement_px"}, "long_press": {"min_duration_ms": "touch_long_press_min_duration_ms", "max_movement_px": "touch_long_press_max_movement_px"}, "swipe": {"min_distance_px": "touch_swipe_min_distance_px", "max_vertical_drift_px": "touch_swipe_max_vertical_drift_px", "max_duration_ms": "touch_swipe_max_duration_ms"}, "reaction": {"enabled": "touch_reaction_enabled", "duration_ms": "touch_reaction_duration_ms", "cooldown_ms": "touch_reaction_cooldown_ms"}},
    "hardware_controller": {"enabled": "hardware_controller_enabled", "transport": "hardware_controller_transport", "serial": {"device": "hardware_controller_serial_device", "baud_rate": "hardware_controller_serial_baud_rate", "dtr": "hardware_controller_serial_dtr", "rts": "hardware_controller_serial_rts"}, "reconnect": {"delay_seconds": "hardware_controller_reconnect_delay_seconds"}, "heartbeat": {"interval_seconds": "hardware_controller_heartbeat_interval_seconds", "timeout_seconds": "hardware_controller_heartbeat_timeout_seconds"}},
    "startup": {"splash": {"enabled": "startup_splash_enabled", "image": "startup_splash_image", "title": "startup_splash_title", "subtitle": "startup_splash_subtitle"},
                "ready_sound": {"enabled": "startup_ready_sound_enabled", "file": "startup_ready_sound_file", "player": "startup_ready_sound_player", "device": "startup_ready_sound_device"}},
    "behavior": {"blink_interval_seconds": "blink_interval_seconds", "gaze_interval_seconds": "gaze_interval_seconds",
                 "face_gaze_smoothing": "face_gaze_smoothing", "reaction_decay_per_second": "reaction_decay_per_second",
                 "imu_reaction_strength": "imu_reaction_strength", "imu_tilt_gaze_strength": "imu_tilt_gaze_strength",
                 "imu_tilt_eye_asymmetry_strength": "imu_tilt_eye_asymmetry_strength",
                 "imu_shake_reaction_strength": "imu_shake_reaction_strength",
                 "imu_impact_reaction_strength": "imu_impact_reaction_strength",
                 "imu_shake_reaction_duration_seconds": "imu_shake_reaction_duration_seconds",
                 "imu_impact_reaction_duration_seconds": "imu_impact_reaction_duration_seconds",
                 "imu_reaction_cooldown_seconds": "imu_reaction_cooldown_seconds",
                 "environmental": {"enabled": "environmental_behavior_enabled",
                    "cold_enter_temperature": "cold_enter_temperature", "cold_exit_temperature": "cold_exit_temperature",
                    "warm_enter_temperature": "warm_enter_temperature", "warm_exit_temperature": "warm_exit_temperature",
                    "air_quality_warning_eco2": "air_quality_warning_eco2", "air_quality_warning_tvoc": "air_quality_warning_tvoc",
                    "air_quality_bad_eco2": "air_quality_bad_eco2", "air_quality_bad_tvoc": "air_quality_bad_tvoc",
                    "confirmation_seconds": "environmental_confirmation_seconds", "recovery_seconds": "environmental_recovery_seconds"}},
    "vision": {"face_tracking_enabled": "face_tracking_enabled", "camera_provider": "camera_provider",
               "camera_resolution": "camera_resolution",
               "capture_fps": "vision_capture_fps", "detection_fps": "face_detection_fps",
               "camera_preview": {"enabled": "camera_preview_enabled", "position": "camera_preview_position",
                                  "scale": "camera_preview_scale", "max_fps": "camera_preview_max_fps",
                                  "show_face_box": "camera_preview_show_face_box",
                                  "show_expression": "camera_preview_show_expression",
                                  "show_confidence": "camera_preview_show_confidence"},
               "detector": {"cascade_path": "cascade_path", "scale_factor": "detector_scale_factor",
                            "min_neighbors": "detector_min_neighbors", "min_size": "detector_min_size"}},
    "expression": {
        "enabled": "expression_enabled", "provider": "expression_provider", "inference_fps": "expression_inference_fps",
        "crop_margin": "expression_crop_margin",
        "smoothing": {"minimum_confidence": "expression_minimum_confidence",
                      "minimum_observations": "expression_minimum_observations",
                      "local_maximum_gap_seconds": "expression_local_maximum_gap_seconds",
                      "neutral_enabled": "expression_neutral_enabled"},
        "local": {"model_path": "expression_model_path", "labels": "expression_labels",
                  "input_size": "expression_input_size", "scale": "expression_scale", "mean": "expression_mean",
                  "swap_rb": "expression_swap_rb", "grayscale": "expression_grayscale"},
        "aws": "cloud_expression",
    },
    "expression_reactions": {"enabled": "expression_reactions_enabled", "min_confidence": "expression_reactions_min_confidence", "confirmation_ms": "expression_reactions_confirmation_ms", "cooldown_ms": "expression_reactions_cooldown_ms", "reaction_duration_ms": "expression_reactions_duration_ms"},
    "object_awareness": {"enabled": "object_awareness_enabled", "model_path": "object_awareness_model_path", "confidence": "object_awareness_confidence", "max_detections": "object_awareness_max_detections", "timeout_seconds": "object_awareness_timeout_seconds"},
    "sensors": {"environmental": {"type": "environmental_type", "provider": "environmental_provider",
                           "enabled": "environmental_enabled",
                           "i2c_address": "environmental_i2c_address",
                           "poll_interval_seconds": "environmental_poll_interval_seconds",
                           "stale_after_seconds": "environmental_stale_after_seconds"},
                "ens160": {"enabled": "ens160_enabled", "provider": "ens160_provider", "i2c_address": "ens160_i2c_address",
                           "poll_interval_seconds": "ens160_poll_interval_seconds",
                           "stale_after_seconds": "ens160_stale_after_seconds"},
                "imu": {"enabled": "imu_enabled", "provider": "imu_provider", "i2c_address": "imu_i2c_address",
                        "poll_interval_seconds": "imu_poll_interval_seconds",
                        "stale_after_seconds": "imu_stale_after_seconds",
                        "motion": {"movement_threshold_m_s2": "imu_motion_movement_threshold_m_s2",
                                   "tilt_exit_threshold_m_s2": "imu_motion_tilt_exit_threshold_m_s2",
                                   "lateral_axis": "imu_motion_lateral_axis",
                                   "forward_axis": "imu_motion_forward_axis",
                                   "tilt_threshold_m_s2": "imu_motion_tilt_threshold_m_s2",
                                   "shake_threshold_deg_s": "imu_motion_shake_threshold_deg_s",
                                   "impact_threshold_m_s2": "imu_motion_impact_threshold_m_s2",
                                   "confirmation_seconds": "imu_motion_confirmation_seconds",
                                   "cooldown_seconds": "imu_motion_cooldown_seconds"}}},
    "logging": {"level": "log_level", "file": "log_file", "expression_diagnostics": "expression_diagnostics",
                "mcp_timing_diagnostics": "mcp_timing_diagnostics"},
}
_PATH_FIELDS = {"appearance_catalog_file", "expression_model_path", "object_awareness_model_path", "cascade_path", "log_file", "startup_ready_sound_file", "startup_splash_image", "voice_stt_model_path", "voice_debug_utterance_wav_path", "tts_local_model_path", "background_idle", "background_listening", "background_thinking", "background_speaking", "background_sleeping", "background_error", "simulation_scenario_file"}
_TUPLE_FIELDS = {"expression_labels", "expression_input_size", "expression_mean",
                 "blink_interval_seconds", "gaze_interval_seconds", "detector_min_size",
                 "interaction_supported_languages", "mqtt_brokers", "esphome_devices",
                 "physical_context_locations", "physical_context_source_locations"}


def _decode(document, schema=_SCHEMA, location="config"):
    _keys(document, schema, location)
    result = {}
    for key, target in schema.items():
        value, name = document[key], f"{location}.{key}"
        if isinstance(target, dict):
            result.update(_decode(value, target, name))
        elif target == "cloud_expression":
            try:
                result[target] = CloudExpressionConfig.from_dict(value)
            except (ValueError, TypeError) as error:
                raise ConfigurationError(f"{name}: {error}") from error
        elif target == "agent_registry":
            from robot.services.agent_identity import AgentIdentity, AgentRegistry
            if not isinstance(value, dict) or set(value) != {"default_agent", "entries"} or not isinstance(value["default_agent"], str):
                raise ConfigurationError(f"{name} must contain default_agent and entries")
            if not isinstance(value["entries"], list):
                raise ConfigurationError(f"{name}.entries must be an array")
            try:
                entries = tuple(AgentIdentity(item["id"], item["permission_profile"], item.get("display_name"), item.get("skin"), item.get("appearance"), item.get("personality"))
                                for item in value["entries"] if isinstance(item, dict) and set(item) <= {"id", "display_name", "permission_profile", "credential", "skin", "appearance", "personality"})
                if len(entries) != len(value["entries"]):
                    raise ValueError("malformed agent entry")
                refs = {}
                for item in value["entries"]:
                    credential = item.get("credential")
                    if credential is not None:
                        if not isinstance(credential, dict) or set(credential) != {"type", "secret_ref"} or credential["type"] != "bearer" or not isinstance(credential["secret_ref"], str) or not credential["secret_ref"].strip(): raise ValueError("invalid credential reference")
                        from robot.secrets import SecretsError, SecretsService
                        try:
                            SecretsService.validate_name(credential["secret_ref"])
                        except SecretsError as error:
                            raise ValueError("invalid credential reference") from error
                        refs[item["id"]] = credential["secret_ref"]
                result[target] = AgentRegistry(value["default_agent"], entries, refs)
            except (KeyError, TypeError, ValueError) as error:
                raise ConfigurationError(f"{name}: invalid configured agents ({error})") from error
        else:
            if target == "camera_resolution" and value == "auto":
                pass
            elif target == "camera_resolution":
                if not isinstance(value, (list, tuple)):
                    raise ConfigurationError(f"{name} must be 'auto' or an array")
                value = tuple(value)
            elif target in _TUPLE_FIELDS:
                if not isinstance(value, (list, tuple)):
                    raise ConfigurationError(f"{name} must be an array")
                value = tuple(value)
            if target in _PATH_FIELDS and value is not None:
                if not isinstance(value, (str, Path)) or not str(value).strip():
                    raise ConfigurationError(f"{name} must be a nonempty path or null")
                value = Path(value)
            result[target] = value
    return result


@dataclass(frozen=True, init=False)
class RuntimeConfig:
    """Typed application settings; JSON is the authoritative default path.

    Existing Python keyword construction remains a compatibility convenience:
    it overlays canonical settings. File/dict loading requires the full schema.
    """

    environmental_type: str
    physical_context_locations: tuple
    physical_context_source_locations: tuple
    mqtt_enabled: bool
    mqtt_brokers: tuple
    esphome_enabled: bool
    esphome_devices: tuple
    simulation_enabled: bool
    simulation_scenario_file: Optional[Path]
    environmental_provider: str
    presence_led_reactions_enabled: bool
    presence_led_entered_duration_ms: int
    presence_led_entered_direction: str
    presence_led_left_duration_ms: int
    presence_led_left_direction: str
    attention_lost_hold_ms: int
    interaction_enabled: bool
    interaction_execution_enabled: bool
    interaction_response_tts_enabled: bool
    interaction_resolver: str
    interaction_default_language: str
    interaction_supported_languages: Tuple[str, ...]
    voice_enabled: bool
    voice_input_device: Optional[str]
    voice_input_device_index: Optional[int]
    voice_capture_sample_rate: Optional[int]
    voice_processing_sample_rate: int
    voice_channels: int
    voice_chunk_ms: int
    voice_speech_start_ms: int
    voice_silence_end_ms: int
    voice_min_utterance_ms: int
    voice_max_utterance_ms: int
    voice_pre_roll_ms: int
    voice_vad_threshold: int
    voice_debug_dump_utterance_wav: bool
    voice_debug_utterance_wav_path: Path
    voice_stt_provider: str
    voice_stt_model_path: Optional[Path]
    voice_stt_language: Optional[str]
    voice_stt_cartesia_model_id: str
    voice_stt_cartesia_language: str
    voice_stt_cartesia_sample_rate: int
    tts_enabled: bool
    tts_provider: str
    tts_local_engine: str
    tts_local_executable: str
    tts_local_model_path: Optional[Path]
    tts_local_speaker_id: Optional[int]
    tts_elevenlabs_voice_id: Optional[str]
    tts_elevenlabs_model_id: str
    tts_elevenlabs_output_format: str
    tts_cartesia_voice_id: Optional[str]
    tts_cartesia_model_id: str
    tts_cartesia_sample_rate: int
    tts_cartesia_speed: float
    tts_cartesia_volume: float
    tts_audio_output_player: str
    tts_audio_output_device: Optional[str]
    tts_audio_output_sample_rate: int
    tts_audio_output_channels: int
    tts_audio_output_sample_width: int
    tts_audio_output_preroll_ms: int
    tts_audio_output_retry_max_attempts: int
    tts_audio_output_retry_delay_ms: int
    tts_audio_output_debug_retain_final_wav: bool
    touch_enabled: bool
    touch_tap_max_duration_ms: int
    touch_tap_max_movement_px: int
    touch_long_press_min_duration_ms: int
    touch_long_press_max_movement_px: int
    touch_swipe_min_distance_px: int
    touch_swipe_max_vertical_drift_px: int
    touch_swipe_max_duration_ms: int
    touch_reaction_enabled: bool
    touch_reaction_duration_ms: int
    touch_reaction_cooldown_ms: int
    hardware_controller_enabled: bool
    hardware_controller_transport: str
    hardware_controller_serial_device: str
    hardware_controller_serial_baud_rate: int
    hardware_controller_serial_dtr: bool
    hardware_controller_serial_rts: bool
    hardware_controller_reconnect_delay_seconds: float
    hardware_controller_heartbeat_interval_seconds: float
    hardware_controller_heartbeat_timeout_seconds: float
    startup_splash_enabled: bool
    startup_splash_image: Optional[Path]
    startup_splash_title: str
    startup_splash_subtitle: str
    startup_ready_sound_enabled: bool
    startup_ready_sound_file: Optional[Path]
    startup_ready_sound_player: str
    startup_ready_sound_device: Optional[str]
    environmental_enabled: bool
    environmental_i2c_address: str
    environmental_poll_interval_seconds: float
    environmental_stale_after_seconds: float
    ens160_enabled: bool
    ens160_provider: str
    ens160_i2c_address: str
    ens160_poll_interval_seconds: float
    ens160_stale_after_seconds: float
    imu_enabled: bool
    imu_provider: str
    imu_i2c_address: str
    imu_poll_interval_seconds: float
    imu_stale_after_seconds: float
    imu_motion_movement_threshold_m_s2: float
    imu_motion_tilt_exit_threshold_m_s2: float
    imu_motion_lateral_axis: str
    imu_motion_forward_axis: str
    imu_motion_tilt_threshold_m_s2: float
    imu_motion_shake_threshold_deg_s: float
    imu_motion_impact_threshold_m_s2: float
    imu_motion_confirmation_seconds: float
    imu_motion_cooldown_seconds: float
    web_enabled: bool
    web_host: str
    web_port: int
    mcp_enabled: bool
    mcp_host: str
    mcp_port: int
    mcp_path: str
    mcp_authentication_mode: str
    mcp_anonymous_permission_profile: str
    agent_registry: object
    appearance_catalog_file: Optional[Path]
    appearance_mode: str
    global_skin_id: Optional[str]
    anonymous_mcp_use_default_agent_skin: bool
    presentation_owner_agent_id: Optional[str]
    display_width: int
    display_height: int
    display_fps: int
    display_backend: str
    fullscreen: bool
    display_transition_seconds: float
    iris_color: str
    eye_shape: str
    base_visual_source: str
    environment_overlays_enabled: bool
    backgrounds_enabled: bool
    background_idle: Optional[Path]
    background_listening: Optional[Path]
    background_thinking: Optional[Path]
    background_speaking: Optional[Path]
    background_sleeping: Optional[Path]
    background_error: Optional[Path]
    background_max_upload_bytes: int
    eye_safe_layer_enabled: bool
    eye_safe_layer_mode: str
    state_effects_enabled: bool
    state_effects_preset: str
    state_effects_palette: str
    state_effects_reduce_motion: bool
    led_ring_enabled: bool
    led_ring_led_count: int
    led_ring_gpio_pin: int
    led_ring_brightness: float
    led_ring_base_color: str
    led_ring_follow_visual_state: bool
    led_ring_update_rate_hz: float
    led_ring_imu_reactions_enabled: bool
    led_ring_directional_strength: float
    led_ring_directional_sector_size: int
    led_ring_shake_strength: float
    led_ring_impact_strength: float
    led_ring_imu_animation_color: str
    led_ring_directional_animation_speed: float
    led_ring_bottom_led_index: int
    led_ring_forward_led_index: int
    led_ring_clockwise: bool
    blink_interval_seconds: Tuple[float, float]
    gaze_interval_seconds: Tuple[float, float]
    face_gaze_smoothing: float
    reaction_decay_per_second: float
    imu_reaction_strength: float
    imu_tilt_gaze_strength: float
    imu_tilt_eye_asymmetry_strength: float
    imu_shake_reaction_strength: float
    imu_impact_reaction_strength: float
    imu_shake_reaction_duration_seconds: float
    imu_impact_reaction_duration_seconds: float
    imu_reaction_cooldown_seconds: float
    environmental_behavior_enabled: bool
    cold_enter_temperature: float
    cold_exit_temperature: float
    warm_enter_temperature: float
    warm_exit_temperature: float
    air_quality_warning_eco2: int
    air_quality_warning_tvoc: int
    air_quality_bad_eco2: int
    air_quality_bad_tvoc: int
    environmental_confirmation_seconds: float
    environmental_recovery_seconds: float
    face_tracking_enabled: bool
    camera_provider: str
    camera_preview_enabled: bool
    camera_preview_position: str
    camera_preview_scale: float
    camera_preview_max_fps: int
    camera_preview_show_face_box: bool
    camera_preview_show_expression: bool
    camera_preview_show_confidence: bool
    camera_resolution: Tuple[int, int] | str
    vision_capture_fps: float
    face_detection_fps: float
    cascade_path: Optional[Path]
    detector_scale_factor: float
    detector_min_neighbors: int
    detector_min_size: Tuple[int, int]
    expression_enabled: bool
    expression_inference_fps: float
    expression_provider: str
    cloud_expression: CloudExpressionConfig
    expression_minimum_confidence: float
    expression_minimum_observations: int
    expression_local_maximum_gap_seconds: float
    expression_neutral_enabled: bool
    expression_model_path: Optional[Path]
    expression_labels: Tuple[str, ...]
    expression_input_size: Tuple[int, int]
    expression_scale: float
    expression_mean: Tuple[float, float, float]
    expression_swap_rb: bool
    expression_grayscale: bool
    expression_diagnostics: bool
    mcp_timing_diagnostics: bool
    expression_crop_margin: float
    expression_reactions_enabled: bool
    expression_reactions_min_confidence: float
    expression_reactions_confirmation_ms: int
    expression_reactions_cooldown_ms: int
    expression_reactions_duration_ms: int
    object_awareness_enabled: bool
    object_awareness_model_path: Optional[Path]
    object_awareness_confidence: float
    object_awareness_max_detections: int
    object_awareness_timeout_seconds: float
    log_level: str
    log_file: Optional[Path]
    _base_dir: Path = field(init=False, repr=False, compare=False)

    def __init__(self, **overrides) -> None:
        # Preserve existing Python calls; new application entry points use from_file.
        if "expression_enabled" not in overrides and (
            overrides.get("expression_model_path") is not None or overrides.get("expression_provider") == "aws"
        ):
            overrides["expression_enabled"] = True
        for name in _PATH_FIELDS & overrides.keys():
            if overrides[name] is not None:
                overrides[name] = Path(overrides[name]).resolve()
        repository = ConfigRepository()
        document = repository.document()
        document.setdefault("physical_context", {"locations": [], "source_locations": []})
        document.setdefault("mqtt", {"enabled": False, "brokers": []})
        document.setdefault("esphome", {"enabled": False, "devices": []})
        appearance = document.setdefault("appearance", {"config_file": None})
        if isinstance(appearance, dict):
            appearance.setdefault("presentation_owner", {"agent_id": None}); appearance.setdefault("mode", "global")
            appearance.setdefault("global_skin_id", None)
            appearance.setdefault("anonymous_mcp_use_default_agent_skin", False)
        if isinstance(document.get("mcp"), dict):
            document["mcp"].setdefault("authentication", {"mode": "bearer", "anonymous_permission_profile": "standard"})
        self._assign(_decode(document), repository.active_path.parent, overrides)

    def _assign(self, values, base_dir, overrides=None):
        values = dict(values)
        names = {f.name for f in fields(self) if f.init}
        if overrides:
            unknown = overrides.keys() - names
            if unknown:
                raise ConfigurationError(f"Unknown configuration overrides: {', '.join(sorted(unknown))}")
            values.update(overrides)
        try:
            values["iris_color"] = IrisColorResolver.normalize(values["iris_color"])
        except (KeyError, ValueError) as error:
            raise ConfigurationError("display.iris_color must be a supported preset name or #RRGGBB") from error
        for name, value in values.items():
            object.__setattr__(self, name, value)
        object.__setattr__(self, "_base_dir", Path(base_dir).resolve())
        self.validate()

    @classmethod
    def from_file(cls, path: Optional[Path] = None, *, overrides=None) -> RuntimeConfig:
        """Load through the one format-aware ConfigRepository boundary."""
        return ConfigRepository(path).load(overrides=overrides)

    @classmethod
    def from_dict(cls, document: dict, *, base_dir: Path, overrides=None, check_paths=True) -> RuntimeConfig:
        """Validate a document, independent of argparse and AWS credentials.

        Editors may skip filesystem checks to repair removed model paths; schema
        and value validation still run. Startup and save always check paths.
        """
        # Step 4C adds an opt-in execution gate.  Older complete documents
        # remain observational rather than being rejected or implicitly enabled.
        document = copy.deepcopy(document)
        spatial_context = document.get("physical_context") if isinstance(document, dict) else None
        if isinstance(spatial_context, dict):
            spatial_counter, spatial_revisions = _spatial_revisions(spatial_context)
            spatial_context.pop("_evidence_revisions", None)
        else:
            spatial_counter, spatial_revisions = 0, {}
        interaction = document.get("interaction") if isinstance(document, dict) else None
        if isinstance(interaction, dict):
            interaction.setdefault("execution_enabled", False)
            interaction.setdefault("response_tts_enabled", False)
        display = document.get("display") if isinstance(document, dict) else None
        if isinstance(display, dict):
            display.setdefault("backend", "auto")
            display.setdefault("backgrounds", {"enabled": False, "idle": None, "listening": None,
                                                "thinking": None, "speaking": None, "sleeping": None,
                                                "error": None, "max_upload_bytes": 4 * 1024 * 1024})
            if isinstance(display["backgrounds"], dict):
                display["backgrounds"].setdefault("max_upload_bytes", 4 * 1024 * 1024)
            display.setdefault("eye_safe_layer", {"enabled": True, "mode": "balanced"})
            display.setdefault("eye_shape", "classic_oval")
            display.setdefault("state_effects", {"enabled": False, "preset": "balanced", "palette": "phos",
                                                  "reduce_motion": False})
            if isinstance(display["state_effects"], dict):
                # Retired in favour of immediate semantic state switching.
                # Consume legacy config safely, but never persist or expose it.
                display["state_effects"].pop("smooth_transitions", None)
                display["state_effects"].setdefault("palette", "phos")
        if isinstance(document, dict):
            if isinstance(document.get("logging"), dict):
                document["logging"].setdefault("mcp_timing_diagnostics", False)
            document.setdefault("physical_context", {"locations": [], "source_locations": []})
            document.setdefault("simulation", {"enabled": False, "scenario_file": None})
            document.setdefault("mqtt", {"enabled": False, "brokers": []})
            if isinstance(document.get("mqtt"), dict):
                for broker in document["mqtt"].get("brokers", ()):
                    if isinstance(broker, dict) and isinstance(broker.get("discovery"), dict):
                        broker["discovery"].setdefault("esphome_announcements", False)
            document.setdefault("esphome", {"enabled": False, "devices": []})
            appearance = document.setdefault("appearance", {"config_file": None})
            if isinstance(appearance, dict):
                appearance.setdefault("presentation_owner", {"agent_id": None}); appearance.setdefault("mode", "global")
                appearance.setdefault("global_skin_id", None)
                appearance.setdefault("anonymous_mcp_use_default_agent_skin", False)
            # MCP was added after the initial canonical configuration schema.
            # Existing complete documents retain the safe local endpoint.
            document.setdefault("mcp", {"enabled": True, "host": "127.0.0.1", "port": 8001, "path": "/mcp"})
            document.setdefault("object_awareness", {"enabled": False, "model_path": None, "confidence": .35, "max_detections": 5, "timeout_seconds": 2.0})
            if isinstance(document.get("mcp"), dict):
                document["mcp"].setdefault("authentication", {"mode": "bearer", "anonymous_permission_profile": "standard"})
            document.setdefault("agents", {"default_agent": "local-agent", "entries": [{"id": "local-agent", "display_name": "Local MCP agent", "permission_profile": "standard"}]})
            document.setdefault("hardware_controller", {"enabled": False, "transport": "serial",
                "serial": {"device": "/dev/ttyACM0", "baud_rate": 115200, "dtr": False, "rts": False},
                "reconnect": {"delay_seconds": 2},
                "heartbeat": {"interval_seconds": 5, "timeout_seconds": 15}})
            controller = document.get("hardware_controller")
            if isinstance(controller, dict) and isinstance(controller.get("serial"), dict):
                controller["serial"].setdefault("dtr", False)
                controller["serial"].setdefault("rts", False)
            sensors = document.get("sensors")
            if isinstance(sensors, dict):
                for name in ("environmental", "ens160", "imu"):
                    if isinstance(sensors.get(name), dict):
                        sensors[name].setdefault("provider", "local")
        result = object.__new__(cls)
        result._assign(_decode(document), base_dir, overrides)
        object.__setattr__(result, "_spatial_revision_counter", spatial_counter)
        object.__setattr__(result, "_spatial_assignment_revisions", spatial_revisions)
        if check_paths:
            result.validate_paths()
        return result

    def spatial_assignment_revision(self, provider_id: str, source_key: str) -> int | None:
        item = getattr(self, "_spatial_assignment_revisions", {}).get((provider_id, source_key))
        return item["revision"] if item is not None else None

    def spatial_assignment_not_before_ns(self, provider_id: str, source_key: str) -> int | None:
        item = getattr(self, "_spatial_assignment_revisions", {}).get((provider_id, source_key))
        return item["not_before_ns"] if item is not None else None

    def to_dict(self) -> dict:
        """Return the complete secret-free dictionary used for editing/persistence."""
        def encode(schema):
            result = {}
            for key, target in schema.items():
                if isinstance(target, dict):
                    result[key] = encode(target)
                else:
                    value = getattr(self, target)
                    if isinstance(value, CloudExpressionConfig):
                        value = asdict(value)
                    elif key == "agents":
                        value = {"default_agent": value.default_agent, "entries": [
                            {"id": item.id, "display_name": item.display_name, "permission_profile": item.permission_profile.value,
                             **({"skin": item.skin} if item.skin is not None else {}),
                             **({"appearance": item.appearance} if item.appearance is not None else {}),
                             **({"credential": {"type": "bearer", "secret_ref": value.credential_refs[item.id]}} if item.id in value.credential_refs else {})}
                            for item in value.entries]}
                    elif isinstance(value, Path):
                        value = str(value)
                    elif isinstance(value, tuple):
                        value = copy.deepcopy(list(value))
                    result[key] = value
            return result
        return encode(_SCHEMA)

    def persistence_document(self, path: Path) -> dict:
        """Return a validated persistence document, with paths rebased for *path*."""
        path = Path(path).resolve()
        document = self.to_dict()
        for section, key, name in ((document["expression"]["local"], "model_path", "expression_model_path"),
                                   (document["vision"]["detector"], "cascade_path", "cascade_path"),
                                   (document["logging"], "file", "log_file")):
            value = self.resolve_path(getattr(self, name))
            if value is not None:
                section[key] = os.path.relpath(value, path.parent)
        for broker in document["mqtt"]["brokers"]:
            ca_file = broker["tls"]["ca_file"]
            if ca_file is not None:
                broker["tls"]["ca_file"] = os.path.relpath(self.resolve_path(Path(ca_file)), path.parent)
        validated = self.from_dict(document, base_dir=path.parent)
        return validated.to_dict()

    def save(self, path: Path) -> None:
        """Atomically persist validated settings, rebasing paths if relocated."""
        ConfigRepository(path).save(self)

    def resolve_path(self, path: Optional[Path]) -> Optional[Path]:
        return None if path is None else (self._base_dir / path).resolve()

    @staticmethod
    def _bundled_asset_path(relative_path: str) -> Path:
        return Path(str(resources.files("robot.assets").joinpath(relative_path)))

    def resolve_startup_splash_image(self) -> Path:
        return self.resolve_path(self.startup_splash_image) or self._bundled_asset_path("images/neon_phos_logo-startup-800x600.png")

    def resolve_startup_ready_sound(self) -> Path:
        return self.resolve_path(self.startup_ready_sound_file) or self._bundled_asset_path("audio/phos-startup.wav")

    @property
    def vision_enabled(self) -> bool:
        return self.face_tracking_enabled or self.expression_enabled or self.camera_preview_enabled

    def validate(self) -> None:
        from robot.mqtt_config import validate_mqtt_settings
        from robot.esphome_config import validate_esphome_settings
        from robot.services.physical_source_registry import validate_physical_context_settings
        try:
            validate_physical_context_settings(self.physical_context_locations, self.physical_context_source_locations)
        except ValueError as error:
            raise ConfigurationError(str(error)) from error
        validate_mqtt_settings(self.mqtt_enabled, self.mqtt_brokers)
        validate_esphome_settings(self.esphome_enabled, self.esphome_devices)
        if type(self.simulation_enabled) is not bool:
            raise ConfigurationError("simulation.enabled must be a boolean")
        if self.simulation_enabled and self.simulation_scenario_file is None:
            raise ConfigurationError("simulation.scenario_file is required when simulation is enabled")
        def number(name, *, minimum=0, inclusive=False, maximum=None, integer=False):
            value = getattr(self, name)
            if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                    or (integer and type(value) is not int)
                    or (value < minimum if inclusive else value <= minimum)
                    or (maximum is not None and value > maximum)):
                raise ConfigurationError(f"{name}: invalid number/range")

        if not isinstance(self.environmental_type, str) or self.environmental_type not in {"bme280", "bmp280"}:
            raise ConfigurationError("sensors.environmental.type must be bme280 or bmp280")
        for config_name, field_name in (("environmental", "environmental"), ("ens160", "ens160"), ("imu", "imu")):
            provider = getattr(self, f"{field_name}_provider")
            if provider not in {"local", "controller"}:
                raise ConfigurationError(f"sensors.{config_name}.provider must be local or controller")
            if provider == "controller" and getattr(self, f"{field_name}_enabled") and not self.hardware_controller_enabled:
                raise ConfigurationError(f"sensors.{config_name}.provider controller requires hardware_controller.enabled")
        if self.hardware_controller_transport != "serial":
            raise ConfigurationError("hardware_controller.transport must be serial")
        if not isinstance(self.hardware_controller_serial_device, str) or not self.hardware_controller_serial_device.strip():
            raise ConfigurationError("hardware_controller.serial.device must be a nonempty path")
        number("hardware_controller_serial_baud_rate", minimum=1200, inclusive=True, maximum=3000000, integer=True)
        if type(self.hardware_controller_serial_dtr) is not bool or type(self.hardware_controller_serial_rts) is not bool:
            raise ConfigurationError("hardware_controller.serial.dtr and rts must be booleans")
        for name in ("hardware_controller_reconnect_delay_seconds", "hardware_controller_heartbeat_interval_seconds", "hardware_controller_heartbeat_timeout_seconds"):
            number(name, minimum=.1, inclusive=True, maximum=3600)
        if self.hardware_controller_heartbeat_timeout_seconds <= self.hardware_controller_heartbeat_interval_seconds:
            raise ConfigurationError("hardware_controller.heartbeat.timeout_seconds must exceed interval_seconds")
        number("environmental_poll_interval_seconds", minimum=1, inclusive=True, maximum=3600)
        number("environmental_stale_after_seconds", maximum=86400)
        if self.environmental_stale_after_seconds <= self.environmental_poll_interval_seconds:
            raise ConfigurationError("sensors.environmental.stale_after_seconds must exceed poll_interval_seconds")
        if not isinstance(self.environmental_i2c_address, str) or self.environmental_i2c_address not in {"0x76", "0x77"}:
            raise ConfigurationError("sensors.environmental.i2c_address must be 0x76 or 0x77")
        number("ens160_poll_interval_seconds", minimum=1, inclusive=True, maximum=3600)
        number("ens160_stale_after_seconds", maximum=86400)
        if self.ens160_stale_after_seconds <= self.ens160_poll_interval_seconds:
            raise ConfigurationError("sensors.ens160.stale_after_seconds must exceed poll_interval_seconds")
        if not isinstance(self.ens160_i2c_address, str) or self.ens160_i2c_address not in {"0x52", "0x53"}:
            raise ConfigurationError("sensors.ens160.i2c_address must be 0x52 or 0x53")
        number("imu_poll_interval_seconds", minimum=.05, inclusive=True, maximum=3600)
        number("imu_stale_after_seconds", maximum=86400)
        if self.imu_stale_after_seconds <= self.imu_poll_interval_seconds:
            raise ConfigurationError("sensors.imu.stale_after_seconds must exceed poll_interval_seconds")
        if not isinstance(self.imu_i2c_address, str) or self.imu_i2c_address not in {"0x68", "0x69"}:
            raise ConfigurationError("sensors.imu.i2c_address must be 0x68 or 0x69")
        for name in ("imu_motion_movement_threshold_m_s2", "imu_motion_tilt_threshold_m_s2",
                     "imu_motion_shake_threshold_deg_s", "imu_motion_impact_threshold_m_s2",
                     "imu_motion_confirmation_seconds"):
            number(name, minimum=.01, inclusive=True, maximum=1000)
        number("imu_motion_tilt_threshold_m_s2", minimum=.01, inclusive=True, maximum=9.80665)
        number("imu_motion_tilt_exit_threshold_m_s2", minimum=.01, inclusive=True, maximum=9.80665)
        if self.imu_motion_tilt_exit_threshold_m_s2 >= self.imu_motion_tilt_threshold_m_s2:
            raise ConfigurationError("IMU tilt exit threshold must be below enter threshold")
        axes = (self.imu_motion_lateral_axis, self.imu_motion_forward_axis)
        if any(not isinstance(axis, str) or axis not in {"x", "y", "z", "-x", "-y", "-z"} for axis in axes):
            raise ConfigurationError("IMU mounting axes must be signed x, y or z")
        if axes[0][-1] == axes[1][-1]:
            raise ConfigurationError("IMU mounting axes must be distinct")
        number("imu_motion_cooldown_seconds", minimum=0, inclusive=True, maximum=3600)
        if self.imu_motion_impact_threshold_m_s2 <= self.imu_motion_movement_threshold_m_s2:
            raise ConfigurationError("sensors.imu.motion.impact_threshold_m_s2 must exceed movement_threshold_m_s2")
        number("led_ring_led_count", minimum=0, inclusive=True, maximum=1024, integer=True)
        number("led_ring_gpio_pin", minimum=0, inclusive=True, maximum=27, integer=True)
        number("led_ring_brightness", minimum=0, inclusive=True, maximum=1)
        number("led_ring_update_rate_hz", minimum=1, inclusive=True, maximum=30)
        number("led_ring_directional_strength", inclusive=True, maximum=1)
        number("led_ring_shake_strength", inclusive=True, maximum=1)
        number("led_ring_impact_strength", inclusive=True, maximum=1)
        number("led_ring_directional_animation_speed", minimum=.1, inclusive=True, maximum=30)
        if self.led_ring_impact_strength <= self.led_ring_shake_strength:
            raise ConfigurationError("LED ring impact strength must exceed shake strength")
        number("led_ring_directional_sector_size", minimum=1, inclusive=True, maximum=64, integer=True)
        number("led_ring_forward_led_index", minimum=0, inclusive=True, maximum=1023, integer=True)
        number("led_ring_bottom_led_index", minimum=0, inclusive=True, maximum=1023, integer=True)
        if self.led_ring_led_count and self.led_ring_forward_led_index >= self.led_ring_led_count:
            raise ConfigurationError("led_ring.forward_led_index must be below led_count")
        if self.led_ring_led_count and self.led_ring_bottom_led_index >= self.led_ring_led_count:
            raise ConfigurationError("led_ring.bottom_led_index must be below led_count")
        if self.led_ring_base_color not in LED_RING_COLOR_RGB:
            raise ConfigurationError("led_ring.base_color must be a supported named color")
        if self.led_ring_imu_animation_color not in LED_RING_COLOR_RGB:
            raise ConfigurationError("led_ring.imu_animation_color must be a supported named color")
        if self.led_ring_enabled and self.led_ring_led_count <= 0:
            raise ConfigurationError("led_ring.led_count must be positive when LED ring is enabled")
        number("web_port", integer=True, maximum=65535)
        try:
            ipaddress.ip_address(self.web_host)
        except (ValueError, TypeError):
            raise ConfigurationError("web.host must be an IPv4 or IPv6 bind address") from None
        if not isinstance(self.web_host, str):
            raise ConfigurationError("web.host must be an IP address string")
        number("mcp_port", integer=True, maximum=65535)
        try:
            ipaddress.ip_address(self.mcp_host)
        except (ValueError, TypeError):
            raise ConfigurationError("mcp.host must be an IPv4 or IPv6 bind address") from None
        if not isinstance(self.mcp_host, str):
            raise ConfigurationError("mcp.host must be an IP address string")
        if not isinstance(self.mcp_path, str) or not self.mcp_path.startswith("/") or self.mcp_path == "/" or "?" in self.mcp_path or "#" in self.mcp_path:
            raise ConfigurationError("mcp.path must be a non-root absolute URL path without query or fragment")
        if self.mcp_authentication_mode not in {"bearer", "none", "mixed"}:
            raise ConfigurationError("mcp.authentication.mode must be bearer, none, or mixed")
        if self.mcp_anonymous_permission_profile not in {"standard", "observer"}:
            raise ConfigurationError("mcp.authentication.anonymous_permission_profile must be standard or observer")
        if self.presentation_owner_agent_id is not None:
            if (not isinstance(self.presentation_owner_agent_id, str)
                    or not self.presentation_owner_agent_id.strip()):
                raise ConfigurationError("appearance.presentation_owner.agent_id must be a nonempty agent ID or null")
            if self.agent_registry.get(self.presentation_owner_agent_id) is None:
                raise ConfigurationError("appearance.presentation_owner.agent_id must reference a configured agent")
        if self.appearance_mode not in {"global", "follow_agent"}:
            raise ConfigurationError("appearance.mode must be global or follow_agent")
        if self.global_skin_id is not None and (not isinstance(self.global_skin_id, str) or not self.global_skin_id.strip()):
            raise ConfigurationError("appearance.global_skin_id must be a nonempty Skin ID or null")
        if type(self.anonymous_mcp_use_default_agent_skin) is not bool:
            raise ConfigurationError("appearance.anonymous_mcp_use_default_agent_skin must be a boolean")

        for name in ("display_width", "display_height", "display_fps", "expression_minimum_observations"):
            number(name, integer=True)
        number("detector_min_neighbors", inclusive=True, integer=True)
        for name in ("display_transition_seconds", "reaction_decay_per_second", "vision_capture_fps",
                     "face_detection_fps", "expression_inference_fps", "expression_local_maximum_gap_seconds",
                     "expression_scale"):
            number(name)
        number("detector_scale_factor", minimum=1)
        number("face_gaze_smoothing", maximum=1)
        number("imu_reaction_strength", inclusive=True, maximum=1)
        number("imu_tilt_gaze_strength", inclusive=True, maximum=1)
        number("imu_tilt_eye_asymmetry_strength", minimum=0, inclusive=True, maximum=.5)
        number("imu_shake_reaction_strength", inclusive=True, maximum=1)
        number("imu_impact_reaction_strength", inclusive=True, maximum=1)
        if self.imu_impact_reaction_strength <= self.imu_shake_reaction_strength:
            raise ConfigurationError("IMU impact reaction strength must exceed shake reaction strength")
        number("imu_shake_reaction_duration_seconds", minimum=.1, inclusive=True, maximum=30)
        number("imu_impact_reaction_duration_seconds", minimum=.1, inclusive=True, maximum=30)
        number("imu_reaction_cooldown_seconds", minimum=0, inclusive=True, maximum=3600)
        for name in ("cold_enter_temperature", "cold_exit_temperature", "warm_enter_temperature", "warm_exit_temperature"):
            number(name, minimum=-50, inclusive=True, maximum=80)
        if not self.cold_enter_temperature < self.cold_exit_temperature < self.warm_exit_temperature < self.warm_enter_temperature:
            raise ConfigurationError("Environmental temperature thresholds must ascend with hysteresis")
        for name in ("air_quality_warning_eco2", "air_quality_warning_tvoc", "air_quality_bad_eco2", "air_quality_bad_tvoc"):
            number(name, minimum=1, inclusive=True, maximum=100000, integer=True)
        if self.air_quality_warning_eco2 >= self.air_quality_bad_eco2 or self.air_quality_warning_tvoc >= self.air_quality_bad_tvoc:
            raise ConfigurationError("Environmental air-quality thresholds must ascend")
        for name in ("environmental_confirmation_seconds", "environmental_recovery_seconds"):
            number(name, minimum=1, inclusive=True, maximum=86400)
        number("expression_minimum_confidence", inclusive=True, maximum=1)
        number("expression_reactions_min_confidence", inclusive=True, maximum=1)
        for name in ("expression_reactions_confirmation_ms", "expression_reactions_cooldown_ms", "expression_reactions_duration_ms"):
            number(name, minimum=0 if name != "expression_reactions_duration_ms" else 1, inclusive=True, maximum=60000, integer=True)
        number("expression_crop_margin", inclusive=True, maximum=.5)
        number("attention_lost_hold_ms", minimum=0, inclusive=True, maximum=60000, integer=True)
        for name in ("voice_processing_sample_rate", "voice_channels", "voice_chunk_ms", "voice_speech_start_ms", "voice_silence_end_ms", "voice_min_utterance_ms", "voice_max_utterance_ms", "voice_vad_threshold"):
            number(name, minimum=1, inclusive=True, maximum=192000 if name == "voice_processing_sample_rate" else 60000, integer=True)
        number("voice_pre_roll_ms", minimum=0, inclusive=True, maximum=1000, integer=True)
        if self.voice_capture_sample_rate is not None:
            number("voice_capture_sample_rate", minimum=8000, inclusive=True, maximum=192000, integer=True)
        if self.voice_processing_sample_rate != 16000 or self.voice_channels != 1:
            raise ConfigurationError("voice.processing requires 16 kHz mono PCM")
        if self.voice_chunk_ms not in {10, 20, 30, 40, 50, 60} or self.voice_speech_start_ms < self.voice_chunk_ms or self.voice_silence_end_ms < self.voice_chunk_ms or self.voice_min_utterance_ms >= self.voice_max_utterance_ms:
            raise ConfigurationError("voice VAD timing is invalid")
        if self.voice_input_device is not None and (not isinstance(self.voice_input_device, str) or not self.voice_input_device.strip()):
            raise ConfigurationError("voice input or STT provider is invalid")
        if self.voice_input_device_index is not None and (type(self.voice_input_device_index) is not int or self.voice_input_device_index < 0):
            raise ConfigurationError("voice.input.device_index must be a nonnegative integer or null")
        if self.voice_debug_utterance_wav_path is None:
            raise ConfigurationError("voice.debug.utterance_wav_path must be a nonempty path")
        if self.voice_stt_provider not in {"local", "cartesia"}:
            raise ConfigurationError("voice.stt.provider must be local or cartesia")
        if (not isinstance(self.interaction_resolver, str) or not self.interaction_resolver.strip()
                or not isinstance(self.interaction_default_language, str) or not self.interaction_default_language.strip()
                or not isinstance(self.interaction_supported_languages, tuple)
                or not self.interaction_supported_languages
                or any(not isinstance(language, str) or not language.strip()
                       for language in self.interaction_supported_languages)):
            raise ConfigurationError("interaction configuration is invalid")
        if self.voice_stt_language is not None and (not isinstance(self.voice_stt_language, str) or not self.voice_stt_language.strip()):
            raise ConfigurationError("voice.stt.language must be a nonempty string or null")
        if (not isinstance(self.voice_stt_cartesia_model_id, str) or not self.voice_stt_cartesia_model_id.strip()
                or not isinstance(self.voice_stt_cartesia_language, str) or not self.voice_stt_cartesia_language.strip()
                or type(self.voice_stt_cartesia_sample_rate) is not int or self.voice_stt_cartesia_sample_rate != 16000):
            raise ConfigurationError("voice.stt.cartesia configuration is invalid")
        if self.tts_provider not in {"local", "elevenlabs", "google", "cartesia"}:
            raise ConfigurationError("tts.provider must be local, elevenlabs, google, or cartesia")
        if self.tts_provider == "local" and self.tts_local_engine != "piper":
            raise ConfigurationError("tts.local.engine must be piper")
        if not isinstance(self.tts_local_executable, str) or not self.tts_local_executable.strip():
            raise ConfigurationError("tts.local.executable must be a nonempty command")
        if self.tts_local_speaker_id is not None and (type(self.tts_local_speaker_id) is not int or self.tts_local_speaker_id < 0):
            raise ConfigurationError("tts.local.speaker_id must be a nonnegative integer or null")
        if self.tts_enabled and self.tts_provider == "local" and self.tts_local_model_path is None:
            raise ConfigurationError("tts.local.model_path is required when local TTS is enabled")
        if self.tts_enabled and self.tts_provider == "elevenlabs":
            if not isinstance(self.tts_elevenlabs_voice_id, str) or not self.tts_elevenlabs_voice_id.strip():
                raise ConfigurationError("tts.elevenlabs.voice_id is required when ElevenLabs TTS is enabled")
            if not isinstance(self.tts_elevenlabs_model_id, str) or not self.tts_elevenlabs_model_id.strip():
                raise ConfigurationError("tts.elevenlabs.model_id must be a nonempty string")
            if self.tts_elevenlabs_output_format not in {"pcm_16000", "pcm_22050", "pcm_24000", "pcm_44100", "pcm_48000"}:
                raise ConfigurationError("tts.elevenlabs.output_format must be a supported PCM format")
        if self.tts_enabled and self.tts_provider == "cartesia":
            if not isinstance(self.tts_cartesia_voice_id, str) or not self.tts_cartesia_voice_id.strip():
                raise ConfigurationError("tts.cartesia.voice_id is required when Cartesia TTS is enabled")
            if not isinstance(self.tts_cartesia_model_id, str) or not self.tts_cartesia_model_id.strip():
                raise ConfigurationError("tts.cartesia.model_id must be a nonempty string")
            number("tts_cartesia_sample_rate", minimum=8000, inclusive=True, maximum=48000, integer=True)
            number("tts_cartesia_speed", minimum=.6, inclusive=True, maximum=1.5)
            number("tts_cartesia_volume", minimum=.5, inclusive=True, maximum=2)
        if not isinstance(self.tts_audio_output_player, str) or self.tts_audio_output_player not in {"aplay", "pipewire"}:
            raise ConfigurationError("tts.audio_output.player must be aplay or pipewire")
        if self.tts_audio_output_device is not None and (not isinstance(self.tts_audio_output_device, str) or not self.tts_audio_output_device.strip()):
            raise ConfigurationError("tts.audio_output.device must be a nonempty ALSA device or null")
        if self.tts_audio_output_player == "pipewire" and self.tts_audio_output_device is not None:
            raise ConfigurationError("tts.audio_output.device must be null for pipewire")
        number("tts_audio_output_preroll_ms", minimum=0, inclusive=True, maximum=10000, integer=True)
        number("tts_audio_output_retry_max_attempts", minimum=1, inclusive=True, maximum=2, integer=True)
        number("tts_audio_output_retry_delay_ms", minimum=0, inclusive=True, maximum=5000, integer=True)
        number("tts_audio_output_sample_rate", minimum=1, inclusive=True, maximum=192000, integer=True)
        if self.tts_audio_output_channels not in {1, 2}:
            raise ConfigurationError("tts.audio_output.channels must be 1 or 2")
        if self.tts_audio_output_sample_width != 2:
            raise ConfigurationError("tts.audio_output.sample_width must be 2")
        for name in ("presence_led_entered_duration_ms", "presence_led_left_duration_ms"):
            number(name, minimum=1, inclusive=True, maximum=60000, integer=True)
        if self.presence_led_entered_direction not in {"clockwise", "counter_clockwise"} or self.presence_led_left_direction not in {"clockwise", "counter_clockwise"}:
            raise ConfigurationError("presence LED directions must be clockwise or counter_clockwise")
        for name in ("ens160_enabled", "environmental_enabled", "environmental_behavior_enabled", "imu_enabled", "led_ring_enabled", "led_ring_follow_visual_state", "led_ring_imu_reactions_enabled", "led_ring_clockwise", "presence_led_reactions_enabled", "voice_enabled", "voice_debug_dump_utterance_wav", "web_enabled", "mcp_enabled", "fullscreen", "face_tracking_enabled", "camera_preview_enabled",
                     "camera_preview_show_face_box", "camera_preview_show_expression", "camera_preview_show_confidence", "expression_enabled", "expression_neutral_enabled",
                     "expression_swap_rb", "expression_grayscale", "expression_diagnostics", "mcp_timing_diagnostics", "expression_reactions_enabled",
                     "startup_splash_enabled", "startup_ready_sound_enabled", "tts_enabled", "tts_audio_output_debug_retain_final_wav",
                     "interaction_enabled", "interaction_execution_enabled", "interaction_response_tts_enabled"):
            if type(getattr(self, name)) is not bool:
                raise ConfigurationError(f"{name} must be a boolean")
        for name in ("expression_input_size", "detector_min_size"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or len(value) != 2 or any(type(v) is not int or v <= 0 for v in value):
                raise ConfigurationError(f"{name} must contain two positive integers")
        if (self.camera_resolution != "auto"
                and (not isinstance(self.camera_resolution, tuple) or len(self.camera_resolution) != 2
                     or any(type(v) is not int or v <= 0 for v in self.camera_resolution))):
            raise ConfigurationError("camera_resolution must be 'auto' or contain two positive integers")
        effective_camera_target = (_AUTO_CAMERA_RESOLUTION if self.camera_resolution == "auto"
                                   else self.camera_resolution)
        if any(size > dimension for size, dimension in zip(self.detector_min_size, effective_camera_target)):
            raise ConfigurationError("vision.detector.min_size cannot exceed camera_resolution")
        for name in ("blink_interval_seconds", "gaze_interval_seconds"):
            value = getattr(self, name)
            if (not isinstance(value, tuple) or len(value) != 2
                    or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in value)
                    or value[1] < value[0]):
                raise ConfigurationError(f"{name} must contain two positive ascending numbers")
        if not isinstance(self.expression_provider, str) or self.expression_provider not in {"local", "aws"}:
            raise ConfigurationError("expression.provider must be local or aws")
        try:
            IrisColorResolver.normalize(self.iris_color)
        except ValueError as error:
            raise ConfigurationError("display.iris_color must be a supported preset name or #RRGGBB") from error
        if self.eye_shape not in {"classic_oval", "round", "expressive", "angular", "compact"}:
            raise ConfigurationError("display.eye_shape must be a supported eye shape")
        if not isinstance(self.display_backend, str) or self.display_backend not in {"auto", "tk", "memory"}:
            raise ConfigurationError("display.backend must be auto, tk, or memory")
        if self.camera_provider not in {"auto", "picamera2", "opencv"}:
            raise ConfigurationError("vision.camera_provider must be auto, picamera2, or opencv")
        if self.base_visual_source not in {item.value for item in VisualSource}:
            raise ConfigurationError("display.base_visual_source must be manual, environment or state")
        if type(self.environment_overlays_enabled) is not bool:
            raise ConfigurationError("display.environment_overlays_enabled must be a boolean")
        if type(self.backgrounds_enabled) is not bool:
            raise ConfigurationError("display.backgrounds.enabled must be a boolean")
        if type(self.background_max_upload_bytes) is not int or not 1 <= self.background_max_upload_bytes <= 16 * 1024 * 1024:
            raise ConfigurationError("display.backgrounds.max_upload_bytes must be an integer between 1 and 16777216")
        if type(self.eye_safe_layer_enabled) is not bool or self.eye_safe_layer_mode not in {"subtle", "balanced", "expressive"}:
            raise ConfigurationError("display.eye_safe_layer requires boolean enabled and subtle, balanced or expressive mode")
        if type(self.state_effects_enabled) is not bool or type(self.state_effects_reduce_motion) is not bool:
            raise ConfigurationError("display.state_effects values must be booleans")
        if self.state_effects_preset not in {"subtle", "balanced", "expressive"}:
            raise ConfigurationError("display.state_effects.preset must be subtle, balanced or expressive")
        if self.state_effects_palette not in {"phos", "cyan", "blue", "violet", "aqua", "amber", "white", "green"}:
            raise ConfigurationError("display.state_effects.palette must be phos, cyan, blue, violet, aqua, amber, white or green")
        for name in ("startup_splash_title", "startup_splash_subtitle"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ConfigurationError(f"{name} must be a nonempty string")
        if not isinstance(self.startup_ready_sound_player, str) or self.startup_ready_sound_player != "aplay":
            raise ConfigurationError("startup.ready_sound.player must be aplay")
        if self.startup_ready_sound_device is not None and (not isinstance(self.startup_ready_sound_device, str) or not self.startup_ready_sound_device.strip()):
            raise ConfigurationError("startup.ready_sound.device must be a nonempty ALSA device or null")
        if not isinstance(self.camera_preview_position, str) or self.camera_preview_position not in {
            "top_left", "top_right", "bottom_left", "bottom_right"
        }:
            raise ConfigurationError("vision.camera_preview.position must be a supported corner")
        number("camera_preview_scale", minimum=0, inclusive=True, maximum=.4)
        if self.camera_preview_scale < .1:
            raise ConfigurationError("vision.camera_preview.scale must be between 0.1 and 0.4")
        number("camera_preview_max_fps", integer=True, maximum=10)
        if not isinstance(self.cloud_expression, CloudExpressionConfig):
            raise ConfigurationError("expression.aws must be CloudExpressionConfig")
        if not isinstance(self.log_level, str) or self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigurationError("logging.level must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        for name in _PATH_FIELDS:
            value = getattr(self, name)
            if value is not None and not isinstance(value, Path):
                raise ConfigurationError(f"{name} must be a Path or null")
        if type(self.object_awareness_enabled) is not bool:
            raise ConfigurationError("object_awareness.enabled must be a boolean")
        number("object_awareness_confidence", inclusive=True, maximum=1)
        number("object_awareness_max_detections", minimum=1, inclusive=True, maximum=5, integer=True)
        number("object_awareness_timeout_seconds", minimum=0, maximum=30)
        if self.object_awareness_enabled and self.object_awareness_model_path is None:
            raise ConfigurationError("Enabled object awareness requires object_awareness.model_path")
        labels = self.expression_labels
        if (not isinstance(labels, tuple) or any(not isinstance(v, str) or not v.strip() for v in labels)
                or len(set(labels)) != len(labels)):
            raise ConfigurationError("expression.local.labels must contain unique nonempty strings")
        if (not isinstance(self.expression_mean, tuple) or len(self.expression_mean) != 3
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in self.expression_mean)):
            raise ConfigurationError("expression.local.mean must contain three finite numbers")
        if self.expression_enabled and self.expression_provider == "local" and (self.expression_model_path is None or not labels):
            raise ConfigurationError("Enabled local expressions require expression.local.model_path and labels")

    def validate_paths(self) -> None:
        """Check active model and explicit detector paths before hardware starts."""
        required = []
        if self.expression_enabled and self.expression_provider == "local":
            required.append(("expression.local.model_path", self.expression_model_path))
        if self.object_awareness_enabled:
            required.append(("object_awareness.model_path", self.object_awareness_model_path))
        if self.vision_enabled and self.cascade_path is not None:
            required.append(("vision.detector.cascade_path", self.cascade_path))
        for name, value in required:
            path = self.resolve_path(value)
            if path is None or not path.is_file() or not os.access(path, os.R_OK):
                raise ConfigurationError(f"{name}: readable file required: {path}")
        log = self.resolve_path(self.log_file)
        if log is not None and (not log.parent.is_dir() or not os.access(log.parent, os.W_OK)
                                or (log.exists() and (not log.is_file() or not os.access(log, os.W_OK)))):
            raise ConfigurationError(f"logging.file: writable file/parent required: {log}")
        if self.startup_ready_sound_enabled:
            sound = self.resolve_startup_ready_sound()
            if not sound.is_file() or not os.access(sound, os.R_OK):
                raise ConfigurationError(f"startup.ready_sound.file: readable file required: {sound}")
        if self.voice_enabled and self.voice_stt_provider == "local" and self.voice_stt_model_path is not None:
            model = self.resolve_path(self.voice_stt_model_path)
            if model is None or not model.is_dir() or not os.access(model, os.R_OK):
                raise ConfigurationError(f"voice.stt.model_path: readable model directory required: {model}")
        if self.simulation_enabled:
            scenario = self.resolve_path(self.simulation_scenario_file)
            if scenario is None or not scenario.is_file() or not os.access(scenario, os.R_OK):
                raise ConfigurationError(f"simulation.scenario_file: readable file required: {scenario}")
        try:
            from robot.ui.backgrounds import validate_background_assets
            validate_background_assets(self)
        except ValueError as error:
            raise ConfigurationError(str(error)) from error
