"""Bounded, non-authoritative ESPHome device discovery candidates."""
from __future__ import annotations
import hashlib, json, time
from collections import OrderedDict

_MAX = 64

class CandidateRegistry:
    def __init__(self, *, clock=time.monotonic, ttl_seconds=900):
        self._clock, self._ttl, self._items = clock, ttl_seconds, OrderedDict()

    def _put(self, mechanism, metadata):
        host, port = metadata.get("host"), metadata.get("port", 6053)
        if not isinstance(host, str) or not host or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid_candidate")
        stable = metadata.get("device_id") or metadata.get("mac_address")
        # A device-supplied stable identity is enough to correlate supported
        # discovery transports.  Without one, network coordinates remain
        # transport-scoped so unrelated advertisements cannot be merged.
        seed = f"id:{stable}".encode() if isinstance(stable, str) and stable else f"{mechanism}:{host}:{port}".encode()
        identifier = hashlib.sha256(seed).hexdigest()[:24]
        now = self._clock(); prior = self._items.get(identifier)
        item = {"candidate_id": identifier, "mechanism": mechanism, "host": host, "port": port,
                "display_name": metadata.get("display_name") if isinstance(metadata.get("display_name"), str) else None,
                "device_id": stable if isinstance(stable, str) else None,
                "first_seen": prior["first_seen"] if prior else now, "last_seen": now,
                "status": "pending_review"}
        self._items[identifier] = item; self._items.move_to_end(identifier)
        while len(self._items) > _MAX: self._items.popitem(last=False)
        return dict(item)

    def manual(self, metadata): return self._put("manual", metadata)

    def mdns(self, metadata): return self._put("mdns", metadata)

    def mqtt(self, topic, payload, *, broker_id=None):
        if not isinstance(topic, str) or not topic.startswith("esphome/discover/") or not isinstance(payload, bytes) or len(payload) > 4096:
            raise ValueError("unsupported_announcement")
        try: data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError): raise ValueError("invalid_announcement") from None
        if not isinstance(data, dict): raise ValueError("invalid_announcement")
        item = self._put("mqtt", {"host": data.get("host"), "port": data.get("port", 6053),
                                   "display_name": data.get("friendly_name") or data.get("name"),
                                   "device_id": data.get("mac_address") or data.get("device_id")})
        if isinstance(broker_id, str):
            item["broker_id"] = broker_id
            self._items[item["candidate_id"]] = dict(item)
        return item

    def list(self):
        now = self._clock()
        for key in tuple(self._items):
            if now - self._items[key]["last_seen"] >= self._ttl: self._items.pop(key)
        return [dict(item) for item in self._items.values()]

    def dismiss(self, candidate_id): return self._items.pop(candidate_id, None) is not None
