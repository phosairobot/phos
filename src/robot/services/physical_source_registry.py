# SPDX-License-Identifier: Apache-2.0
"""Configuration-backed spatial metadata resolver for physical sources."""
from __future__ import annotations

import re
from dataclasses import dataclass

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")


def _valid_id(value: object) -> bool:
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def validate_physical_context_settings(locations: object, source_locations: object) -> None:
    if not isinstance(locations, (list, tuple)) or not isinstance(source_locations, (list, tuple)):
        raise ValueError("physical_context locations and source_locations must be arrays")
    if len(locations) > 64 or len(source_locations) > 256:
        raise ValueError("physical_context registry exceeds its bounded capacity")
    location_ids = set()
    location_names = set()
    for location in locations:
        if (not isinstance(location, dict) or set(location) != {"id", "name"}
                or not _valid_id(location.get("id")) or not isinstance(location.get("name"), str)
                or not location["name"].strip() or len(location["name"]) > 128
                or any(ord(char) < 32 for char in location["name"])):
            raise ValueError("physical_context invalid location")
        if location["id"] in location_ids:
            raise ValueError("physical_context location ids must be unique")
        normalized_name = location["name"].strip().casefold()
        if normalized_name in location_names:
            raise ValueError("physical_context location names must be unique")
        location_ids.add(location["id"])
        location_names.add(normalized_name)
    selectors = set()
    for assignment in source_locations:
        if (not isinstance(assignment, dict) or set(assignment) != {"provider_id", "source_key", "location_id"}
                or not _valid_id(assignment.get("provider_id")) or not _valid_id(assignment.get("source_key"))
                or assignment.get("location_id") not in location_ids):
            raise ValueError("physical_context invalid source location assignment")
        selector = (assignment["provider_id"], assignment["source_key"])
        if selector in selectors:
            raise ValueError("physical_context source location assignments must be unique")
        selectors.add(selector)


@dataclass(frozen=True)
class PhysicalSourceRegistry:
    """Resolve durable selectors without retaining observations or provider state."""
    locations: dict[str, dict]
    assignments: dict[tuple[str, str], str]

    @classmethod
    def from_settings(cls, locations=(), source_locations=()):
        validate_physical_context_settings(locations, source_locations)
        return cls({item["id"]: {"id": item["id"], "name": item["name"].strip()} for item in locations},
                   {(item["provider_id"], item["source_key"]): item["location_id"] for item in source_locations})

    @staticmethod
    def source_key(provider_id: str, observation_source_id: str) -> str | None:
        prefix = provider_id + "/"
        if not isinstance(observation_source_id, str) or not observation_source_id.startswith(prefix):
            return None
        remainder = observation_source_id[len(prefix):]
        return remainder.split("/", 1)[0] if remainder else None

    def resolve(self, provider_id: str, observation_source_id: str) -> dict | None:
        source_key = self.source_key(provider_id, observation_source_id)
        if source_key is None:
            return None
        location_id = self.assignments.get((provider_id, source_key))
        return {"provider_id": provider_id, "source_key": source_key,
                "location": dict(self.locations[location_id]) if location_id else None}
