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


def _error(field=None, guidance=None) -> None:
    # Do not echo user input: it may contain a misplaced credential.
    from robot.config import ConfigurationError

    if field:
        raise ConfigurationError(f"mqtt: invalid broker or source configuration; mqtt.brokers.{field}: {guidance}")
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
        labels = value.removesuffix(".").split(".")
        return all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                   for label in labels)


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
            _error("id", "use a unique identifier (1–64 letters, digits, underscore, dot or hyphen); native-controller is reserved.")
        identities.add(provider_id)
        if not _host(broker["host"]):
            _error("host", "enter a DNS hostname, IPv4 address or unbracketed IPv6 address.")
        if not _text(broker["client_id"], maximum=128):
            _error("client_id", "enter a client identifier of 1–128 characters.")
        if type(broker["port"]) is not int or not 1 <= broker["port"] <= 65535:
            _error("port", "enter an integer from 1 to 65535.")
        connection = (broker["host"].lower(), broker["port"], broker["client_id"])
        if connection in client_connections:
            _error("client_id", "use a distinct client identifier for each connection to the same host and port.")
        client_connections.add(connection)
        for field in ("username_ref", "password_ref"):
            value = broker[field]
            if value is not None and (
                not isinstance(value, str)
                or not _REF.fullmatch(value)
                or len(value) > 128
            ):
                _error(field, "enter a dot-separated secret reference or leave blank.")
        if broker["password_ref"] and not broker["username_ref"]:
            _error("username_ref", "configure a username when using a password.")
        tls = broker["tls"]
        if (
            not isinstance(tls, dict)
            or set(tls) != {"enabled", "ca_file"}
            or type(tls["enabled"]) is not bool
        ):
            _error()
        if tls["ca_file"] is not None and not _text(tls["ca_file"], maximum=512):
            _error("tls.ca_file", "enter a CA file path of at most 512 characters or leave blank.")
        if not tls["enabled"] and tls["ca_file"] is not None:
            _error("tls.enabled", "enable TLS when specifying a CA file.")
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
            _error("retry_max_seconds", "must be at least the initial reconnect delay.")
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
            or set(discovery) - {"enabled", "prefix", "esphome_announcements"}
            or type(discovery["enabled"]) is not bool
            or type(discovery.get("esphome_announcements", False)) is not bool
            or not _topic(discovery["prefix"])
            or discovery["prefix"].startswith("$")
            or any(not part for part in discovery["prefix"].split("/"))
        ):
            _error("discovery.prefix", "use nonempty topic segments without wildcards or a leading dollar sign.")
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
            _error("discovery.enabled", "enable discovery for brokers without manual sensor mappings.")
        source_ids = set()
        for source in sources:
            if isinstance(source, dict) and "zone" in source:
                _error("sources.zone", "migrate legacy MQTT zone to physical_context.source_locations before loading.")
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
            for key in ("device_id", "entity_id", "clock_domain"):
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


def preserve_mqtt_authorization(previous, desired, *, reviewed=False, runtime=()):
    """Detach desired settings and fence discovery trust across broker changes.

    Only the explicit discovery review operation can grant a new approval.
    Connection and clock-policy changes require that review again. Manual
    mappings remain explicit administrator-owned configuration.
    """
    from copy import deepcopy

    desired = dict(deepcopy(desired), brokers=[deepcopy(b) for b in desired["brokers"]])
    old = {broker['id']: broker for broker in previous['brokers']}
    # Failed invalidation persistence must not be bypassed by a later benign
    # replacement. Carry the running provider's stricter fence into this save.
    invalidated = {(broker['id'], approval['candidate_id'], approval['revision'])
                   for broker in runtime for approval in broker.get('discovery_approvals', [])
                   if approval.get('invalidated')}
    keys = ('id', 'host', 'port', 'client_id', 'username_ref', 'password_ref',
            'protocol', 'tls', 'trusted_clock_domains', 'max_clock_skew_seconds')
    for broker in desired['brokers']:
        prior = old.get(broker['id'])
        defaults = {"trusted_clock_domains": [], "max_clock_skew_seconds": 300}
        same_boundary = prior is not None and all(
            prior.get(key, defaults.get(key)) == broker.get(key, defaults.get(key))
            for key in keys)
        if same_boundary:
            same_boundary = (prior.get('discovery', {}).get('prefix', 'homeassistant') ==
                             broker.get('discovery', {}).get('prefix', 'homeassistant'))
        approved = {a['candidate_id']: a for a in prior.get('discovery_approvals', [])} if prior else {}
        for approval in broker.get('discovery_approvals', []):
            key = (broker['id'], approval['candidate_id'], approval['revision'])
            if (not same_boundary or key in invalidated
                    or (not reviewed and approved.get(approval['candidate_id']) != approval)):
                approval['invalidated'] = True
    return desired


def mqtt_settings_equal(left, right):
    """Compare effective broker settings, independent of approval list order."""
    if left is None or right is None:
        return False
    def normalized(settings):
        result = dict(settings)
        result.setdefault("trusted_clock_domains", [])
        result.setdefault("max_clock_skew_seconds", 300)
        result.setdefault("discovery", {"enabled": False, "prefix": "homeassistant"})
        result["discovery_approvals"] = sorted(settings.get("discovery_approvals", []),
                                                key=lambda approval: approval["candidate_id"])
        return result
    return normalized(left) == normalized(right)
