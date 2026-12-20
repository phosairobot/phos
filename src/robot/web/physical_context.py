# SPDX-License-Identifier: Apache-2.0
"""Small admin forms for the canonical physical-context configuration."""
from __future__ import annotations

import re
import unicodedata

from robot.config import ConfigurationError, RuntimeConfig
from robot.hardware.native_provider import NATIVE_MEASUREMENTS


def sources(document):
    """Configured identities only; listing never grants observation access."""
    items = []
    for key, (quantity, _unit) in NATIVE_MEASUREMENTS.items():
        items.append({"provider_id": "native-controller", "source_key": key,
                      "name": key.replace("_", " ").title(), "provider": "USB · PHOS Controller", "quantity": quantity})
    items.append({"provider_id": "native-controller", "source_key": "imu", "name": "Motion / IMU",
                  "provider": "USB · PHOS Controller", "quantity": "motion"})
    items.append({"provider_id": "native-controller", "source_key": "air_quality", "name": "Air quality status",
                  "provider": "USB · PHOS Controller", "quantity": "availability"})
    for broker in document["mqtt"]["brokers"]:
        for source in broker["sources"]:
            items.append({"provider_id": broker["id"], "source_key": source["id"],
                          "name": source.get("entity_id") or source.get("device_id") or source["id"],
                          "provider": f"MQTT · {broker['id']}", "quantity": source["quantity"]})
        for approval in broker.get("discovery_approvals", []):
            if not approval.get("invalidated"):
                mapping = approval["mapping"]
                items.append({"provider_id": broker["id"], "source_key": mapping["id"],
                              "name": approval.get("display_name") or mapping["id"],
                              "provider": f"MQTT · {broker['id']}", "quantity": mapping["quantity"]})
    for device in document["esphome"]["devices"]:
        for mapping in device["mappings"]:
            items.append({"provider_id": device["id"], "source_key": mapping["id"],
                          "name": mapping["display_name"],
                          "provider": f"ESPHome · {device['display_name']}", "quantity": mapping["quantity"]})
    assignments = {(item["provider_id"], item["source_key"]): item["location_id"]
                   for item in document["physical_context"]["source_locations"]}
    for item in items:
        item["location_id"] = assignments.get((item["provider_id"], item["source_key"]))
    counts = {}
    for item in items:
        label = (item["name"].casefold(), item["provider"].casefold())
        counts[label] = counts.get(label, 0) + 1
    for item in items:
        item["duplicate_name"] = counts[(item["name"].casefold(), item["provider"].casefold())] > 1
    return items


def location_id_for(name, existing):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:54].rstrip("-") or "location"
    used = {item["id"] for item in existing}
    candidate, index = base, 2
    while candidate in used:
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def save_action(configuration, form):
    """One revision checked, validated and atomically persisted YAML mutation."""
    allowed = {"csrf_token", "revision", "action", "location_id", "name", "confirm", "sources"}
    if set(form) - allowed:
        raise ConfigurationError("Unexpected Physical Context fields.")
    with configuration.lock:
        document = configuration.read()
        if form.get("revision") != configuration.revision(document):
            raise ConfigurationError("Configuration changed since this page was loaded. Reload before saving.")
        spatial = document["physical_context"]
        locations, assignments = spatial["locations"], spatial["source_locations"]
        action, location_id = form.get("action"), form.get("location_id", "").strip()
        if action in {"add", "rename"}:
            name = form.get("name", "").strip()
            if not name or any(item["name"].casefold() == name.casefold() and item["id"] != location_id
                               for item in locations):
                raise ConfigurationError("Location names must be nonempty and unique.")
            if action == "add":
                locations.append({"id": location_id_for(name, locations), "name": name})
            else:
                target = next((item for item in locations if item["id"] == location_id), None)
                if target is None:
                    raise ConfigurationError("Unknown location.")
                target["name"] = name
        elif action == "delete":
            if form.get("confirm") != "yes":
                raise ConfigurationError("Confirm location deletion.")
            if any(item["location_id"] == location_id for item in assignments):
                raise ConfigurationError("Remove source assignments before deleting this location.")
            target = next((item for item in locations if item["id"] == location_id), None)
            if target is None:
                raise ConfigurationError("Unknown location.")
            locations.remove(target)
        elif action == "assign":
            selected = form.getlist("sources")
            available = {f"{item['provider_id']}/{item['source_key']}": (item["provider_id"], item["source_key"])
                         for item in sources(document)}
            if not selected or len(selected) != len(set(selected)) or any(key not in available for key in selected):
                raise ConfigurationError("Select one or more configured physical sources.")
            if location_id and location_id not in {item["id"] for item in locations}:
                raise ConfigurationError("Unknown location.")
            selectors = {available[key] for key in selected}
            assignments[:] = [item for item in assignments
                              if (item["provider_id"], item["source_key"]) not in selectors]
            if location_id:
                assignments.extend({"provider_id": provider_id, "source_key": source_key, "location_id": location_id}
                                   for provider_id, source_key in selectors)
        else:
            raise ConfigurationError("Unknown Physical Context action.")
        candidate = RuntimeConfig.from_dict(document, base_dir=configuration.path.parent)
        configuration.repository.save(candidate)
