# SPDX-License-Identifier: Apache-2.0
"""Bounded, non-executable translation of MQTT discovery metadata.

This parser does not subscribe, approve mappings, or produce observations.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from robot.mqtt_config import _topic

MAX_CONFIG_BYTES = 16384
MAX_COMPONENTS = 32
MAX_DEPTH = 8
MAX_METADATA = 128

# Deliberately omit ambiguous classes, including generic VOC and vibration.
_NUMERIC = {
    "temperature": ("temperature_c", {"°C": "c", "°F": "f"}),
    "humidity": ("humidity_percent", {"%": "%rh"}),
    "pressure": ("pressure_hpa", {"hPa": "hpa", "Pa": "pa"}),
    "illuminance": ("illuminance_lux", {"lx": "lx"}),
    "distance": ("distance_m", {"m": "m", "cm": "cm"}),
    "pm1": ("pm1_ug_m3", {"µg/m³": "ug/m3", "μg/m³": "ug/m3"}),
    "pm25": ("pm2_5_ug_m3", {"µg/m³": "ug/m3", "μg/m³": "ug/m3"}),
    "pm10": ("pm10_ug_m3", {"µg/m³": "ug/m3", "μg/m³": "ug/m3"}),
}
_BINARY = {
    "motion": ("motion", "moving", "stationary"),
    "occupancy": ("occupancy", "occupied", "unoccupied"),
    "presence": ("presence", "present", "absent"),
    "door": ("contact", "open", "closed"),
    "window": ("contact", "open", "closed"),
    "opening": ("contact", "open", "closed"),
}
_ALIASES = {
    "sug_dsp_prc": "suggested_display_precision",
    "stat_t": "state_topic",
    "dev_cla": "device_class",
    "stat_cla": "state_class",
    "unit_of_meas": "unit_of_measurement",
    "val_tpl": "value_template",
    "uniq_id": "unique_id",
    "dev": "device",
    "avty_t": "availability_topic",
    "pl_avail": "payload_available",
    "pl_not_avail": "payload_not_available",
    "pl_on": "payload_on",
    "pl_off": "payload_off",
    "cmps": "components",
    "p": "platform",
}
_TEMPLATE = re.compile(r"\{\{\s*value_json((?:\.[A-Za-z_][A-Za-z0-9_]*){1,4})\s*\}\}\Z")
_SUPPORTED_KEYS = {
    "state_topic",
    "suggested_display_precision",
    "device_class",
    "state_class",
    "unit_of_measurement",
    "value_template",
    "unique_id",
    "device",
    "availability_topic",
    "payload_available",
    "payload_not_available",
    "payload_on",
    "payload_off",
    "platform",
    "name",
    "~",
    "origin",
    "o",
    "qos",
}


class DiscoveryError(ValueError):
    """Safe category only, never untrusted payload text."""


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DiscoveryError("duplicate_key")
        result[key] = value
    return result


def _depth(value, level=0):
    if level > MAX_DEPTH:
        raise DiscoveryError("nesting_limit")
    if isinstance(value, dict):
        for child in value.values():
            _depth(child, level + 1)
    elif isinstance(value, list):
        for child in value:
            _depth(child, level + 1)


def _canonical(value):
    result = {}
    for key, item in value.items():
        key = _ALIASES.get(key, key)
        if key in result:
            raise DiscoveryError("ambiguous_alias")
        result[key] = item
    return result


def _text(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= MAX_METADATA
        and all(ord(c) >= 32 for c in value)
    )


def _expand(topic, base):
    if not isinstance(topic, str):
        raise DiscoveryError("missing_state_topic")
    if topic.startswith("~"):
        if not _topic(base):
            raise DiscoveryError("invalid_topic_base")
        topic = base + topic[1:]
    elif topic.endswith("~"):
        if not _topic(base):
            raise DiscoveryError("invalid_topic_base")
        topic = topic[:-1] + base
    if not _topic(topic):
        raise DiscoveryError("invalid_topic")
    return topic


@dataclass(frozen=True)
class DiscoveryCandidate:
    candidate_id: str
    provider_id: str
    config_topic: str
    component_id: str
    component: str
    unique_id: str | None
    metadata: dict
    mapping: dict | None
    diagnostic: str | None
    unsupported_fingerprint: str | None = None


def candidate_revision(candidate: DiscoveryCandidate) -> str:
    """Bind review to interpretation and identity, excluding display metadata."""
    value = {
        "provider_id": candidate.provider_id,
        "config_topic": candidate.config_topic,
        "component_id": candidate.component_id,
        "component": candidate.component,
        "unique_id": candidate.unique_id,
        "mapping": candidate.mapping,
        "diagnostic": candidate.diagnostic,
        "unsupported_fingerprint": candidate.unsupported_fingerprint,
    }
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def _candidate(provider_id, topic, component_id, platform, raw, shared):
    cid = hashlib.sha256(
        (provider_id + "\0" + topic + "\0" + component_id).encode()
    ).hexdigest()[:32]
    meta = {}
    unique = None
    try:
        data = dict(shared)
        data.update(_canonical(raw))
        if platform not in {"sensor", "binary_sensor"}:
            raise DiscoveryError("unsupported_component")
        if set(data) - _SUPPORTED_KEYS:
            raise DiscoveryError("unsupported_feature")
        # Unknown interpretation-related fields must not silently change semantics.
        for field in (
            "availability",
            "availability_template",
            "json_attributes_template",
            "payload_reset",
            "expire_after",
        ):
            if field in data:
                raise DiscoveryError("unsupported_feature")
        # Presentation precision does not affect measurement interpretation or
        # source authorization; reject malformed values rather than accepting
        # arbitrary unknown configuration as harmless metadata.
        if "suggested_display_precision" in data and (
            type(data["suggested_display_precision"]) is not int
            or not 0 <= data["suggested_display_precision"] <= 255
        ):
            raise DiscoveryError("invalid_metadata")
        unique = data.get("unique_id")
        if unique is not None and not _text(unique):
            raise DiscoveryError("invalid_identity")
        name = data.get("name")
        if name is not None and not _text(name):
            raise DiscoveryError("invalid_metadata")
        if name is not None:
            meta["name"] = name
        device = data.get("device", {})
        if not isinstance(device, dict):
            raise DiscoveryError("invalid_metadata")
        # A display-only device name helps administrators find a sensor; it
        # does not grant identity or participate in the authorization revision.
        device_name = device.get("name")
        if _text(device_name):
            meta["device_name"] = device_name
        for key, alias in (
            ("identifiers", "ids"),
            ("manufacturer", "mf"),
            ("model", "mdl"),
        ):
            value = device.get(key, device.get(alias))
            if isinstance(value, list):
                if not 1 <= len(value) <= 8 or not all(_text(v) for v in value):
                    raise DiscoveryError("invalid_metadata")
            elif value is not None and not _text(value):
                raise DiscoveryError("invalid_metadata")
            if value is not None:
                meta[key] = value
        state_topic = _expand(data.get("state_topic"), data.get("~"))
        device_class = data.get("device_class")
        if not isinstance(device_class, str):
            raise DiscoveryError("ambiguous_semantics")
        template = data.get("value_template")
        field = None
        if template is not None:
            match = _TEMPLATE.fullmatch(template) if isinstance(template, str) else None
            if not match:
                raise DiscoveryError("unsupported_template")
            field = match.group(1)[1:]
        if platform == "sensor":
            if device_class not in _NUMERIC:
                raise DiscoveryError("ambiguous_semantics")
            quantity, units = _NUMERIC[device_class]
            unit = units.get(data.get("unit_of_measurement"))
            if unit is None:
                raise DiscoveryError("unsupported_unit")
            mapping = {
                "quantity": quantity,
                "unit": unit,
                "format": "json" if field else "scalar",
            }
        else:
            if device_class not in _BINARY:
                raise DiscoveryError("ambiguous_semantics")
            quantity, on, off = _BINARY[device_class]
            payload_on, payload_off = (
                data.get("payload_on", "ON"),
                data.get("payload_off", "OFF"),
            )
            if (
                not _text(payload_on)
                or not _text(payload_off)
                or payload_on == payload_off
            ):
                raise DiscoveryError("invalid_payload_mapping")
            mapping = {
                "quantity": quantity,
                "unit": None,
                "format": "json" if field else "mapped",
                "value_map": {payload_on: on, payload_off: off},
            }
        mapping.update(
            {"id": "discovery-" + cid, "topic": state_topic, "stale_after_seconds": 120}
        )
        if field:
            mapping["field"] = field
        if unique:
            mapping["entity_id"] = unique
        ids = meta.get("identifiers")
        if ids:
            mapping["device_id"] = ids[0] if isinstance(ids, list) else ids
        if "availability_topic" in data:
            availability = _expand(data["availability_topic"], data.get("~"))
            available, unavailable = (
                data.get("payload_available", "online"),
                data.get("payload_not_available", "offline"),
            )
            if (
                availability == state_topic
                or not _text(available)
                or not _text(unavailable)
                or available == unavailable
            ):
                raise DiscoveryError("invalid_availability")
            mapping.update(
                availability_topic=availability,
                available_payload=available,
                unavailable_payload=unavailable,
            )
        meta.update(device_class=device_class, state_class=data.get("state_class"))
        if meta["state_class"] is not None and not _text(meta["state_class"]):
            raise DiscoveryError("invalid_metadata")
        return DiscoveryCandidate(
            cid, provider_id, topic, component_id, platform, unique, meta, mapping, None
        )
    except (DiscoveryError, TypeError) as error:
        category = (
            str(error) if isinstance(error, DiscoveryError) else "invalid_configuration"
        )
        return DiscoveryCandidate(
            cid,
            provider_id,
            topic,
            component_id,
            platform,
            None,
            {},
            None,
            category,
            hashlib.sha256(
                json.dumps(
                    {"shared": shared, "component": raw},
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                ).encode("ascii")
            ).hexdigest(),
        )


def parse_discovery(provider_id, prefix, topic, payload):
    """Return candidates, or () for removal; caller owns lifecycle and approval."""
    if not _text(provider_id) or not _topic(prefix) or not _topic(topic):
        raise DiscoveryError("invalid_identity")
    parts = topic.split("/")
    root = prefix.split("/")
    if (
        parts[: len(root)] != root
        or len(parts) not in (len(root) + 3, len(root) + 4)
        or parts[-1] != "config"
        or any(not x or "+" in x or "#" in x for x in parts)
    ):
        raise DiscoveryError("invalid_discovery_topic")
    platform = parts[len(root)]
    if not isinstance(payload, bytes) or len(payload) > MAX_CONFIG_BYTES:
        raise DiscoveryError("payload_limit")
    if not payload:
        return ()
    try:
        document = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_object,
            parse_constant=lambda _: (_ for _ in ()).throw(
                DiscoveryError("invalid_json")
            ),
        )
        _depth(document)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise DiscoveryError("invalid_json") from None
    if not isinstance(document, dict):
        raise DiscoveryError("invalid_json")
    document = _canonical(document)
    if platform != "device":
        return (_candidate(provider_id, topic, "", platform, document, {}),)
    components = document.get("components")
    if not isinstance(components, dict) or len(components) > MAX_COMPONENTS:
        raise DiscoveryError("component_limit")
    shared = {k: v for k, v in document.items() if k != "components"}
    candidates = []
    for key, value in components.items():
        if not _text(key) or not isinstance(value, dict):
            raise DiscoveryError("invalid_component")
        item = _canonical(value)
        item_platform = item.get("platform")
        if not isinstance(item_platform, str):
            raise DiscoveryError("invalid_component")
        # The explicit {p: ...} form is an individual component removal.
        if len(item) == 1:
            cid = hashlib.sha256(
                (provider_id + "\0" + topic + "\0" + key).encode()
            ).hexdigest()[:32]
            candidates.append(
                DiscoveryCandidate(
                    cid,
                    provider_id,
                    topic,
                    key,
                    item_platform,
                    None,
                    {},
                    None,
                    "component_removed",
                )
            )
            continue
        candidates.append(
            _candidate(provider_id, topic, key, item_platform, item, shared)
        )
    return tuple(candidates)
