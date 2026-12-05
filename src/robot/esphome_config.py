# SPDX-License-Identifier: Apache-2.0
"""Validation for optional, read-only ESPHome Native API providers."""
from __future__ import annotations

import ipaddress
import math
import re
import base64

from robot.physical import MEASUREMENT_UNITS

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_REF = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]+)+\Z")
_KEYS = {"id", "display_name", "enabled", "host", "port", "encryption_key_ref",
         "timeout_seconds", "retry_initial_seconds", "retry_max_seconds", "mappings", "zone"}
_MAPPING_KEYS = {"id", "entity_key", "entity_type", "display_name", "quantity", "unit",
                 "enabled", "stale_after_seconds", "value_map"}
_BINARY = {"presence": {"present", "absent", "unknown"}, "occupancy": {"occupied", "unoccupied", "unknown"},
           "motion": {"moving", "stationary", "unknown"}, "contact": {"open", "closed", "unknown"},
           "proximity": {"near", "far", "unknown"}}


def _error() -> None:
    from robot.config import ConfigurationError
    raise ConfigurationError("esphome: invalid device configuration")


def _text(value: object, maximum: int = 253) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= maximum and all(ord(c) >= 32 for c in value)


def _host(value: object) -> bool:
    if not _text(value):
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                   for label in value.removesuffix(".").split("."))


def validate_esphome_settings(enabled: object, devices: object) -> None:
    """Validate bounded, explicit connection settings without reading secrets."""
    if type(enabled) is not bool or not isinstance(devices, (tuple, list)) or len(devices) > 8:
        _error()
    identities: set[str] = set()
    endpoints: set[tuple[str, int]] = set()
    for device in devices:
        if not isinstance(device, dict) or set(device) not in (_KEYS, _KEYS - {"zone"}):
            _error()
        zone = device.get("zone")
        if zone is not None and (not _text(zone, 128) or zone != zone.strip()):
            _error()
        identifier = device["id"]
        if (not isinstance(identifier, str) or not _ID.fullmatch(identifier)
                or identifier in identities or identifier == "native-controller"):
            _error()
        identities.add(identifier)
        if not _text(device["display_name"], 128) or not _host(device["host"]):
            _error()
        if type(device["enabled"]) is not bool or type(device["port"]) is not int or not 1 <= device["port"] <= 65535:
            _error()
        endpoint = (device["host"].lower(), device["port"])
        if endpoint in endpoints:
            _error()
        endpoints.add(endpoint)
        ref = device["encryption_key_ref"]
        if not isinstance(ref, str) or not _REF.fullmatch(ref) or len(ref) > 128:
            _error()
        for key in ("timeout_seconds", "retry_initial_seconds", "retry_max_seconds"):
            value = device[key]
            if type(value) not in (int, float) or not math.isfinite(value) or not .1 <= value <= 3600:
                _error()
        if device["retry_initial_seconds"] > device["retry_max_seconds"]:
            _error()
        mappings = device["mappings"]
        if not isinstance(mappings, list) or len(mappings) > 64:
            _error()
        mapping_ids, entity_keys = set(), set()
        for mapping in mappings:
            if not isinstance(mapping, dict) or set(mapping) != _MAPPING_KEYS:
                _error()
            if (not isinstance(mapping["id"], str) or not _ID.fullmatch(mapping["id"])
                    or mapping["id"] in mapping_ids or type(mapping["entity_key"]) is not int
                    or mapping["entity_key"] < 0 or mapping["entity_key"] in entity_keys):
                _error()
            mapping_ids.add(mapping["id"]); entity_keys.add(mapping["entity_key"])
            if mapping["entity_type"] not in {"numeric_sensor", "binary_sensor"} or not _text(mapping["display_name"], 128):
                _error()
            if type(mapping["enabled"]) is not bool or type(mapping["stale_after_seconds"]) not in (int, float) or not 1 <= mapping["stale_after_seconds"] <= 86400:
                _error()
            quantity, unit = mapping["quantity"], mapping["unit"]
            if mapping["entity_type"] == "numeric_sensor":
                if quantity not in MEASUREMENT_UNITS or unit != MEASUREMENT_UNITS[quantity] or mapping["value_map"] is not None:
                    _error()
            else:
                values = _BINARY.get(quantity)
                if values is None or unit is not None or not isinstance(mapping["value_map"], dict) or not mapping["value_map"]:
                    _error()
                if any(not isinstance(key, str) or value not in values for key, value in mapping["value_map"].items()):
                    _error()


def esphome_settings_equal(left: dict | None, right: dict | None) -> bool:
    """Compare transport and mapping settings; zone metadata is non-runtime."""
    if left is None or right is None:
        return left is right
    return ({key: value for key, value in left.items() if key != "zone"}
            == {key: value for key, value in right.items() if key != "zone"})


def validate_encryption_key(value: object) -> None:
    """Validate the 32-byte Base64 Noise PSK without retaining or echoing it."""
    if not isinstance(value, str) or not value or len(value) > 128:
        _error()
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        _error()
    if len(decoded) != 32:
        _error()
