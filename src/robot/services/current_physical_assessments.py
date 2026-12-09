# SPDX-License-Identifier: Apache-2.0
"""Bounded, request-local assessments of authorized current physical evidence."""
from __future__ import annotations

import math
from collections import defaultdict

from robot.physical import MEASUREMENT_UNITS

_ENVIRONMENTAL = frozenset({"temperature_c", "humidity_percent", "pressure_hpa",
                            "aht21_temperature_c", "eco2_ppm", "tvoc_ppb", "aqi_uba",
                            "co2_ppm", "illuminance_lux", "pm1_ug_m3", "pm2_5_ug_m3", "pm10_ug_m3"})
MAX_COMPARISONS = 16


def build_current_assessments(observations: list[dict], locations: list[dict]) -> list[dict]:
    """Use only already-authorized rows; never infer absent or hidden sources."""
    visible = {item["id"]: item for item in locations}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in observations:
        location = row.get("location")
        if not isinstance(location, dict) or location.get("id") not in visible:
            continue
        grouped[location["id"]].append(row)

    results = []
    usable_temperatures: dict[str, list[dict]] = {}
    for location_id in sorted(visible):
        location = visible[location_id]
        evidence = []
        temperatures = []
        for row in sorted(grouped[location_id], key=lambda item: (item.get("provider", {}).get("id", ""), item.get("source_id", ""))):
            quantity, unit, value = row.get("quantity"), row.get("unit"), row.get("value")
            if quantity not in _ENVIRONMENTAL or unit != MEASUREMENT_UNITS.get(quantity):
                continue
            if (row.get("status") != "available" or not row.get("fresh") or
                    isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                continue
            source = {"provider_id": row["provider"]["id"], "source_id": row["source_id"]}
            fact = {"source": source, "quantity": quantity, "value": value, "unit": unit,
                    "received_at": row.get("received_at"), "age_seconds": row.get("age_seconds"),
                    "observed_at": row.get("observed_at"),
                    "source_time_reliable": row.get("source_time_reliable", False),
                    "clock_trust": row.get("clock_trust", "unknown"),
                    "provenance": list(row.get("provenance") or ())}
            evidence.append(fact)
            if quantity == "temperature_c":
                temperatures.append(fact)
        usable_temperatures[location_id] = temperatures
        results.append({"type": "location_environmental_evidence", "rule_version": "current-evidence-v1",
                        "location": dict(location), "outcome": "available" if evidence else "insufficient_evidence",
                        "reason": None if evidence else "no_eligible_observations", "evidence": evidence,
                        "explanation": ("Current environmental observations are listed individually."
                                        if evidence else "No eligible current environmental observation is available.")})

    # One source per location is required. Ambiguity is explicit; no arbitrary selection.
    eligible = []
    for location_id in sorted(usable_temperatures):
        temperatures = usable_temperatures[location_id]
        if len(temperatures) == 1:
            eligible.append((location_id, temperatures[0]))
    comparisons = 0
    for index, (left_id, left) in enumerate(eligible):
        for right_id, right in eligible[index + 1:]:
            if comparisons >= MAX_COMPARISONS:
                return results
            difference = left["value"] - right["value"]
            relation = "warmer" if difference > 0 else "cooler" if difference < 0 else "equal"
            results.append({"type": "location_temperature_comparison", "rule_version": "temperature-difference-v1",
                            "location": dict(visible[left_id]), "compared_with": dict(visible[right_id]),
                            "outcome": "available", "reason": None,
                            "result": {"relation": relation, "difference": difference, "quantity": "temperature_c", "unit": "c"},
                            "evidence": [left, right],
                            "explanation": (f"{visible[left_id]['name']} is {abs(difference):g} °C {relation} than "
                                            f"{visible[right_id]['name']}." if difference else
                                            f"{visible[left_id]['name']} and {visible[right_id]['name']} have equal reported temperatures.")})
            comparisons += 1
    return results
