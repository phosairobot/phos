# SPDX-License-Identifier: Apache-2.0
"""Validation of the MQTT section owned by the canonical RuntimeConfig."""

from __future__ import annotations

import math
import ipaddress
import re

from robot.physical import MEASUREMENT_UNITS

_BROKER_KEYS = {
    "id",
    "host",
    "port",
    "client_id",
    "username_ref",
    "password_ref",
    "protocol",
    "tls",
    "keepalive",
    "timeout_seconds",
    "qos",
    "retry_initial_seconds",
    "retry_max_seconds",
    "sources",
}
_BROKER_OPTIONAL = {
    "trusted_clock_domains",
    "max_clock_skew_seconds",
    "discovery",
    "discovery_approvals",
}
_SOURCE_KEYS = {
    "id",
    "device_id",
    "entity_id",
    "topic",
    "quantity",
    "format",
    "field",
    "unit",
    "stale_after_seconds",
    "expected_interval_seconds",
    "availability_topic",
    "available_payload",
    "unavailable_payload",
    "value_map",
    "zone",
    "timestamp_field",
    "clock_domain",
    "upstream_id_field",
}
_ENUMS = {
    "presence": {"present", "absent", "unknown"},
    "occupancy": {"occupied", "unoccupied", "unknown"},
    "motion": {"moving", "stationary", "unknown"},
    "contact": {"open", "closed", "unknown"},
    "proximity": {"near", "far", "unknown"},
}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_REF = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+\Z")


def _error() -> None:
    # Do not echo user input: it may contain a misplaced credential.
    from robot.config import ConfigurationError

    raise ConfigurationError("mqtt: invalid broker or source configuration")


def _text(value, *, maximum=128):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and all(ord(c) >= 32 for c in value)
    )


def _number(value, minimum, maximum):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and minimum <= value <= maximum
    )


def _topic(value):
    return (
        _text(value, maximum=256)
        and "+" not in value
        and "#" not in value
        and "\x00" not in value
    )


def _host(value):
    if not _text(value, maximum=253):
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", value) is not None


def validate_mqtt_settings(enabled, brokers):
    if (
        type(enabled) is not bool
        or not isinstance(brokers, (list, tuple))
        or len(brokers) > 4
    ):
        _error()
    identities = set()
    client_connections = set()
    for broker in brokers:
        if (
            not isinstance(broker, dict)
            or not _BROKER_KEYS <= set(broker)
            or set(broker) - _BROKER_KEYS - _BROKER_OPTIONAL
        ):
            _error()
        provider_id = broker["id"]
        if (
            not isinstance(provider_id, str)
            or not _ID.fullmatch(provider_id)
            or provider_id == "native-controller"
            or provider_id in identities
        ):
            _error()
        identities.add(provider_id)
        if not _host(broker["host"]) or not _text(broker["client_id"], maximum=128):
            _error()
        if type(broker["port"]) is not int or not 1 <= broker["port"] <= 65535:
            _error()
        connection = (broker["host"].lower(), broker["port"], broker["client_id"])
        if connection in client_connections:
            _error()
        client_connections.add(connection)
        for field in ("username_ref", "password_ref"):
            value = broker[field]
            if value is not None and (
                not isinstance(value, str)
                or not _REF.fullmatch(value)
                or len(value) > 128
            ):
                _error()
        if broker["password_ref"] and not broker["username_ref"]:
            _error()
        tls = broker["tls"]
        if (
            not isinstance(tls, dict)
            or set(tls) != {"enabled", "ca_file"}
            or type(tls["enabled"]) is not bool
        ):
            _error()
        if tls["ca_file"] is not None and not _text(tls["ca_file"], maximum=512):
            _error()
        if not tls["enabled"] and tls["ca_file"] is not None:
            _error()
        if (
            not isinstance(broker["protocol"], str)
            or broker["protocol"] not in {"3.1.1", "5"}
            or type(broker["qos"]) is not int
            or broker["qos"] not in (0, 1, 2)
        ):
            _error()
        if type(broker["keepalive"]) is not int or not 1 <= broker["keepalive"] <= 3600:
            _error()
        for key in ("timeout_seconds", "retry_initial_seconds", "retry_max_seconds"):
            if not _number(broker[key], 0.1, 3600):
                _error()
        if broker["retry_initial_seconds"] > broker["retry_max_seconds"]:
            _error()
        domains = broker.get("trusted_clock_domains", [])
        if (
            not isinstance(domains, list)
            or len(domains) > 32
            or any(not _text(domain) for domain in domains)
            or len(domains) != len(set(domains))
        ):
            _error()
        if not _number(broker.get("max_clock_skew_seconds", 300), 0, 86400):
            _error()
        discovery = broker.get(
            "discovery", {"enabled": False, "prefix": "homeassistant"}
        )
        if (
            not isinstance(discovery, dict)
            or set(discovery) != {"enabled", "prefix"}
            or type(discovery["enabled"]) is not bool
            or not _topic(discovery["prefix"])
            or discovery["prefix"].startswith("$")
            or any(not part for part in discovery["prefix"].split("/"))
        ):
            _error()
        sources = broker["sources"]
        approvals = broker.get("discovery_approvals", [])
        if not isinstance(approvals, list) or len(approvals) > 64:
            _error()
        approved_ids = set()
        for approval in approvals:
            if (
                not isinstance(approval, dict)
                or set(approval) - {"invalidated"}
                != {
                    "candidate_id",
                    "revision",
                    "config_topic",
                    "component_id",
                    "display_name",
                    "mapping",
                }
                or type(approval.get("invalidated", False)) is not bool
                or not isinstance(approval["candidate_id"], str)
                or not re.fullmatch(r"[0-9a-f]{32}", approval["candidate_id"])
                or not isinstance(approval["revision"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", approval["revision"])
                or not _topic(approval["config_topic"])
                or not isinstance(approval["component_id"], str)
                or len(approval["component_id"]) > 128
                or (
                    approval["display_name"] is not None
                    and not _text(approval["display_name"])
                )
                or approval["candidate_id"] in approved_ids
            ):
                _error()
            approved_ids.add(approval["candidate_id"])
        if approvals:
            # Validate proposals with the same source schema as manual mappings.
            staged = dict(broker)
            staged.pop("discovery_approvals", None)
            staged["sources"] = (
                list(sources) + [item["mapping"] for item in approvals]
                if isinstance(sources, list)
                else sources
            )
            validate_mqtt_settings(enabled, [staged])
        if (
            not isinstance(sources, list)
            or len(sources) > 64
            or (not sources and not discovery["enabled"])
        ):
            _error()
        source_ids = set()
        for source in sources:
            if (
                not isinstance(source, dict)
                or set(source) - _SOURCE_KEYS
                or not {
                    "id",
                    "topic",
                    "quantity",
                    "format",
                    "unit",
                    "stale_after_seconds",
                }
                <= set(source)
            ):
                _error()
            sid = source["id"]
            if (
                not isinstance(sid, str)
                or not _ID.fullmatch(sid)
                or sid in source_ids
                or not _topic(source["topic"])
                or len(provider_id) + len(sid) + 1 > 128
            ):
                _error()
            if discovery["enabled"]:
                prefix = discovery["prefix"] + "/"
                for name in ("topic", "availability_topic"):
                    topic = source.get(name)
                    if isinstance(topic, str) and topic.startswith(prefix):
                        parts = topic[len(prefix) :].split("/")
                        if (
                            len(parts) in (3, 4)
                            and parts[0] in {"sensor", "binary_sensor", "device"}
                            and parts[-1] == "config"
                        ):
                            _error()
            source_ids.add(sid)
            quantity = source["quantity"]
            if not isinstance(quantity, str) or (
                quantity not in MEASUREMENT_UNITS and quantity not in _ENUMS
            ):
                _error()
            if not isinstance(source["format"], str) or source["format"] not in {
                "scalar",
                "json",
                "mapped",
            }:
                _error()
            if quantity in MEASUREMENT_UNITS:
                unit = source["unit"]
                canonical = MEASUREMENT_UNITS[quantity]
                if not isinstance(unit, str) or unit not in {
                    canonical,
                    *(
                        {"f"}
                        if canonical == "c"
                        else {"pa"}
                        if canonical == "hpa"
                        else {"cm"}
                        if canonical == "m"
                        else set()
                    ),
                }:
                    _error()
                if source["format"] == "mapped":
                    _error()
            elif source["unit"] is not None or source["format"] not in {
                "mapped",
                "json",
            }:
                _error()
            if not _number(source["stale_after_seconds"], 0.1, 86400):
                _error()
            if "expected_interval_seconds" in source and (
                not _number(source["expected_interval_seconds"], 0.1, 86400)
                or source["expected_interval_seconds"] >= source["stale_after_seconds"]
            ):
                _error()
            for key in ("device_id", "entity_id", "zone", "clock_domain"):
                if source.get(key) is not None and not _text(source[key]):
                    _error()
            for key in ("field", "timestamp_field", "upstream_id_field"):
                if source.get(key) is not None and (
                    source["format"] != "json"
                    or not _text(source[key])
                    or len(source[key].split(".")) > 4
                    or any(not x for x in source[key].split("."))
                ):
                    _error()
            if source["format"] == "json" and not source.get("field"):
                _error()
            if source.get("clock_domain") is not None and not source.get(
                "timestamp_field"
            ):
                _error()
            topic = source.get("availability_topic")
            if topic is not None and (
                not _topic(topic)
                or topic == source["topic"]
                or not _text(source.get("available_payload"))
                or not _text(source.get("unavailable_payload"))
                or source["available_payload"] == source["unavailable_payload"]
            ):
                _error()
            if topic is None and (
                source.get("available_payload") is not None
                or source.get("unavailable_payload") is not None
            ):
                _error()
            mapping = source.get("value_map")
            if quantity in _ENUMS:
                if (
                    not isinstance(mapping, dict)
                    or not 1 <= len(mapping) <= 16
                    or any(
                        not _text(k)
                        or not isinstance(v, str)
                        or v not in _ENUMS[quantity]
                        for k, v in mapping.items()
                    )
                ):
                    _error()
            elif mapping is not None:
                _error()
