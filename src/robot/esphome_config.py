# SPDX-License-Identifier: Apache-2.0
"""Validation for optional, read-only ESPHome Native API providers."""
from __future__ import annotations

import ipaddress
import math
import re

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_REF = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]+)+\Z")
_KEYS = {"id", "display_name", "enabled", "host", "port", "encryption_key_ref",
         "timeout_seconds", "retry_initial_seconds", "retry_max_seconds"}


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
        if not isinstance(device, dict) or set(device) != _KEYS:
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


def esphome_settings_equal(left: dict | None, right: dict | None) -> bool:
    return left == right
