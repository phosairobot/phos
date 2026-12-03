# SPDX-License-Identifier: Apache-2.0
"""Optional, read-only ESPHome Native API provider foundation."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from copy import deepcopy
from datetime import datetime, timezone

from robot.physical import (ObservationKind, ObservationStatus, PhysicalConnection,
                            PhysicalObservation, PhysicalProviderError, PhysicalProviderStatus)

_MAX_ENTITIES = 256
_DIAGNOSTIC_TIMEOUT = 10
logger = logging.getLogger(__name__)


class ESPHomeNativeAPIProvider:
    """One explicit encrypted ESPHome connection; it never emits observations in 05A."""
    def __init__(self, core, settings, *, secrets_factory, client_factory=None,
                 clock=time.monotonic, jitter=random.uniform, generation=1,
                 initial_state_grace_seconds=2.0):
        self._core, self._settings = core, deepcopy(settings)
        self._secrets_factory, self._factory = secrets_factory, client_factory
        self._clock, self._jitter, self._generation = clock, jitter, generation
        self._initial_state_grace_seconds = initial_state_grace_seconds
        self._provider_id = settings["id"]
        self._retired = False
        self._task = self._stop = None
        self._connection = PhysicalConnection.DISCONNECTED
        self._error = None
        self._last_attempt = self._last_connected = None
        self._inventory, self._device_info = (), None
        self._entities = {}
        self._reconnecting = False
        self._session = 0
        self._sink = None
        self._connected_monotonic = None
        self._mapping_epochs = {item["id"]: 1 for item in settings.get("mappings", ())}
        self._accepted = self._rejected = self._withheld = self._unauthorized = 0

    @property
    def provider_id(self): return self._provider_id
    @property
    def retired(self): return self._retired
    @property
    def configuration(self): return deepcopy(self._settings)

    def retire(self):
        self._retired = True
        self._session += 1

    def inventory(self): return [dict(item) for item in self._inventory]

    def diagnostics(self):
        return {"provider_id": self.provider_id, "connection": self._connection.value,
                "last_connection_attempt": self._last_attempt,
                "last_successful_connection": self._last_connected,
                "reconnecting": self._reconnecting, "entity_inventory_count": len(self._inventory),
                "device": dict(self._device_info) if self._device_info else None,
                "last_error": self._error.code if self._error else None,
                "accepted": self._accepted, "rejected": self._rejected,
                "initial_withheld": self._withheld, "unauthorized": self._unauthorized,
                "mappings": [{"id": item["id"], "enabled": item["enabled"]} for item in self._settings["mappings"]]}

    def snapshot(self):
        return PhysicalProviderStatus(self.provider_id, self._connection,
                                      self._connection is PhysicalConnection.CONNECTED,
                                      generation=self._generation, error=self._error)

    async def start(self, sink):
        if self._retired: raise RuntimeError("provider_retired")
        if self._task and not self._task.done(): return
        self._stop = asyncio.Event()
        self._sink = sink
        self._task = self._core.tasks.create(self._run(), name=f"esphome:{self.provider_id}")

    async def stop(self):
        self.retire()
        if self._stop: self._stop.set()
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None
        self._sink = None
        self._connection = PhysicalConnection.DISCONNECTED

    async def _new_client(self):
        try:
            secret = self._secrets_factory().get_secret(self._settings["encryption_key_ref"])
        except Exception:
            raise RuntimeError("secret_unavailable")
        if not isinstance(secret, str) or not secret.strip():
            raise RuntimeError("missing_encryption_key")
        if self._factory: return self._factory(self._settings, secret)
        try:
            from aioesphomeapi import APIClient
        except ImportError as error:
            raise RuntimeError("missing_dependency") from error
        return APIClient(self._settings["host"], self._settings["port"], noise_psk=secret)

    @staticmethod
    def _safe_value(value, maximum=128):
        return value if type(value) in (str, int, float, bool) and (type(value) is not str or len(value) <= maximum) else None

    def _inventory_entry(self, entity):
        # Keep protocol metadata only. Values/state are never retained in 05A.
        names = ("key", "object_id", "name", "device_class", "unit_of_measurement", "state_class", "device_id")
        entry = {name: self._safe_value(getattr(entity, name, None)) for name in names}
        entry["entity_type"] = type(entity).__name__.removesuffix("Info")
        return {key: value for key, value in entry.items() if value is not None}

    @staticmethod
    def _entity_records(result):
        """Extract Native API entity descriptions, never user services or containers."""
        # aioesphomeapi >=46 returns (entities, user_services).  Keep accepting
        # a plain list for injected clients used by older integrations/tests.
        if isinstance(result, tuple) and len(result) == 2 and all(isinstance(item, list) for item in result):
            records = result[0]
        elif isinstance(result, list):
            records = result
        else:
            raise ValueError("invalid_entity_inventory")
        return [item for item in records if not isinstance(item, (list, tuple, dict, set))
                and type(getattr(item, "key", None)) is int]

    def _device_entry(self, info):
        names = ("name", "friendly_name", "mac_address", "model", "manufacturer")
        return {name: value for name in names if (value := self._safe_value(getattr(info, name, None))) is not None}

    @classmethod
    async def test_connection(cls, settings, encryption_key, *, client_factory=None, timeout_seconds=_DIAGNOSTIC_TIMEOUT):
        """One encrypted, non-subscribing diagnostic connection.

        This deliberately does not instantiate a provider or state callback.
        """
        from robot.esphome_config import validate_encryption_key
        validate_encryption_key(encryption_key)
        if type(timeout_seconds) not in (int, float) or not .1 <= timeout_seconds <= _DIAGNOSTIC_TIMEOUT:
            raise ValueError("invalid_timeout")
        client = None
        try:
            if client_factory:
                client = client_factory(settings, encryption_key)
            else:
                try:
                    from aioesphomeapi import APIClient
                except ImportError as error:
                    raise RuntimeError("missing_dependency") from error
                client = APIClient(settings["host"], settings["port"], noise_psk=encryption_key)
            await asyncio.wait_for(client.connect(login=True), timeout_seconds)
            info = await asyncio.wait_for(client.device_info(), timeout_seconds)
            entities = cls._entity_records(await asyncio.wait_for(client.list_entities_services(), timeout_seconds))
            helper = object.__new__(cls)
            return {"ok": True, "device": helper._device_entry(info),
                    "inventory": [helper._inventory_entry(item) for item in list(entities)[:_MAX_ENTITIES]]}
        except asyncio.TimeoutError:
            return {"ok": False, "error": "timeout"}
        except Exception as error:
            code = str(error) if str(error) in {"missing_dependency"} else "connection_failed"
            return {"ok": False, "error": code}
        finally:
            if client is not None:
                await cls._disconnect(None, client)

    def _mapping(self, key):
        mapping = next((item for item in self._settings["mappings"] if item["entity_key"] == key and item["enabled"]), None)
        entity = self._entities.get(key)
        if mapping is None or entity is None: return None
        kind = type(entity).__name__
        if mapping["entity_type"] == "numeric_sensor" and kind != "SensorInfo": return None
        if mapping["entity_type"] == "binary_sensor" and kind != "BinarySensorInfo": return None
        return mapping

    def external_observation_state(self, source_id):
        if self._retired or self._connection is not PhysicalConnection.CONNECTED or not isinstance(source_id, str):
            return None
        prefix = self.provider_id + "/"
        if not source_id.startswith(prefix): return None
        parts = source_id[len(prefix):].split("/")
        if len(parts) != 2: return None
        mapping = next((item for item in self._settings["mappings"] if item["id"] == parts[0] and item["enabled"]), None)
        if mapping is None or parts[1] != f"{self._generation}-{self._mapping_epochs[mapping['id']]}": return None
        return {"authorized": True, "provider_type": "esphome", "availability": "online",
                "stale_after_seconds": mapping["stale_after_seconds"], "display_name": mapping["display_name"]}

    async def _state(self, state, session):
        if self._retired or session != self._session or self._connection is not PhysicalConnection.CONNECTED:
            return
        if self._clock() - self._connected_monotonic < self._initial_state_grace_seconds:
            self._withheld += 1
            return
        mapping = self._mapping(getattr(state, "key", None))
        if mapping is None:
            self._unauthorized += 1
            return
        value = getattr(state, "state", None)
        try:
            if mapping["entity_type"] == "numeric_sensor":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("invalid_value")
                value = float(value)
            else:
                value = mapping["value_map"].get(str(value).lower())
                if value is None: raise ValueError("invalid_binary_state")
            source_id = f"{self.provider_id}/{mapping['id']}/{self._generation}-{self._mapping_epochs[mapping['id']]}"
            item = PhysicalObservation(self.provider_id, source_id, self._generation,
                ObservationKind.MEASUREMENT, {"quantity": mapping["quantity"], "value": value, "unit": mapping["unit"]},
                device_id=(str(self._device_info.get("mac_address")) if self._device_info and self._device_info.get("mac_address") else None),
                entity_id=str(mapping["entity_key"]), status=ObservationStatus.AVAILABLE,
                provenance=("esphome-native-api",), limitations=("receipt_time_only",))
            result = await self._sink(item)
            if result.accepted: self._accepted += 1
            else:
                self._rejected += 1
                logger.debug("ESPHome observation rejected provider=%s mapping=%s reason=%s", self.provider_id, mapping["id"], result.code)
        except (ValueError, TypeError, OverflowError):
            self._rejected += 1

    def set_mapping_enabled(self, mapping_id, enabled):
        """Runtime authorization fence; persistence remains the configuration owner."""
        for item in self._settings["mappings"]:
            if item["id"] == mapping_id:
                if item["enabled"] != enabled:
                    item["enabled"] = enabled
                    self._mapping_epochs[mapping_id] += 1
                return
        raise ValueError("unknown_mapping")

    async def _disconnect(self, client):
        method = getattr(client, "disconnect", None)
        if method:
            try: await method()
            except Exception: pass

    async def _run(self):
        delay = self._settings["retry_initial_seconds"]
        while not self._retired and self._stop and not self._stop.is_set():
            self._connection, self._last_attempt = PhysicalConnection.CONNECTING, datetime.now(timezone.utc).isoformat()
            session, disconnected = self._session + 1, asyncio.Event()
            self._session = session
            client = None
            phase = "authentication"
            try:
                client = await self._new_client()
                callback = lambda connected: (not connected and not self._retired and session == self._session and disconnected.set())
                setter = getattr(client, "set_connection_state_callback", None)
                if setter: setter(callback)
                await asyncio.wait_for(client.connect(login=True), self._settings["timeout_seconds"])
                logger.debug("ESPHome authentication succeeded provider=%s", self.provider_id)
                phase = "device_info"
                info = await asyncio.wait_for(client.device_info(), self._settings["timeout_seconds"])
                phase = "inventory"
                entities = self._entity_records(await asyncio.wait_for(client.list_entities_services(), self._settings["timeout_seconds"]))
                if self._retired or session != self._session: continue
                entities = entities[:_MAX_ENTITIES]
                phase = "inventory_processing"
                self._device_info = self._device_entry(info)
                self._inventory = tuple(self._inventory_entry(entity) for entity in entities)
                self._entities = {getattr(entity, "key", None): entity for entity in entities
                                  if type(getattr(entity, "key", None)) is int}
                logger.debug("ESPHome inventory provider=%s returned=%d retained=%d",
                             self.provider_id, len(entities), len(self._inventory))
                def state_callback(state):
                    if self._retired or session != self._session: return
                    self._core.tasks.create(self._state(state, session), name=f"esphome-state:{self.provider_id}")
                client.subscribe_states(state_callback)
                self._connection, self._error = PhysicalConnection.CONNECTED, None
                self._connected_monotonic = self._clock()
                self._last_connected, self._reconnecting, delay = datetime.now(timezone.utc).isoformat(), False, self._settings["retry_initial_seconds"]
                stop_wait = asyncio.create_task(self._stop.wait())
                gone_wait = asyncio.create_task(disconnected.wait())
                await asyncio.wait({stop_wait, gone_wait}, return_when=asyncio.FIRST_COMPLETED)
                for task in (stop_wait, gone_wait): task.cancel()
                await asyncio.gather(stop_wait, gone_wait, return_exceptions=True)
            except asyncio.CancelledError: raise
            except Exception as error:
                # Never surface library messages because they may contain endpoint/auth details.
                code = str(error) if str(error) in {"missing_dependency", "missing_encryption_key", "secret_unavailable"} else "connection_failed"
                self._error, self._connection = PhysicalProviderError(code, retryable=True), PhysicalConnection.UNAVAILABLE
                logger.debug("ESPHome %s failed provider=%s reason=%s", phase, self.provider_id, code)
            finally:
                if client is not None: await self._disconnect(client)
            if self._retired or self._stop.is_set(): break
            self._reconnecting = True
            await asyncio.sleep(min(self._settings["retry_max_seconds"], delay * self._jitter(.8, 1.2)))
            delay = min(self._settings["retry_max_seconds"], delay * 2)
