# SPDX-License-Identifier: Apache-2.0
"""Optional, read-only ESPHome Native API provider foundation."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from copy import deepcopy
from datetime import datetime, timezone

from robot.physical import PhysicalConnection, PhysicalProviderError, PhysicalProviderStatus

_MAX_ENTITIES = 256
logger = logging.getLogger(__name__)


class ESPHomeNativeAPIProvider:
    """One explicit encrypted ESPHome connection; it never emits observations in 05A."""
    def __init__(self, core, settings, *, secrets_factory, client_factory=None,
                 clock=time.monotonic, jitter=random.uniform, generation=1):
        self._core, self._settings = core, deepcopy(settings)
        self._secrets_factory, self._factory = secrets_factory, client_factory
        self._clock, self._jitter, self._generation = clock, jitter, generation
        self._provider_id = settings["id"]
        self._retired = False
        self._task = self._stop = None
        self._connection = PhysicalConnection.DISCONNECTED
        self._error = None
        self._last_attempt = self._last_connected = None
        self._inventory, self._device_info = (), None
        self._reconnecting = False
        self._session = 0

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
                "last_error": self._error.code if self._error else None}

    def snapshot(self):
        return PhysicalProviderStatus(self.provider_id, self._connection,
                                      self._connection is PhysicalConnection.CONNECTED,
                                      generation=self._generation, error=self._error)

    async def start(self, sink):
        del sink  # 05A deliberately has no canonical observation ingress.
        if self._retired: raise RuntimeError("provider_retired")
        if self._task and not self._task.done(): return
        self._stop = asyncio.Event()
        self._task = self._core.tasks.create(self._run(), name=f"esphome:{self.provider_id}")

    async def stop(self):
        self.retire()
        if self._stop: self._stop.set()
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None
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
        return value if isinstance(value, (str, int, float, bool)) and (not isinstance(value, str) or len(value) <= maximum) else None

    def _inventory_entry(self, entity):
        # Keep protocol metadata only. Values/state are never retained in 05A.
        names = ("key", "object_id", "name", "device_class", "unit_of_measurement", "state_class", "device_id")
        entry = {name: self._safe_value(getattr(entity, name, None)) for name in names}
        entry["entity_type"] = type(entity).__name__.removesuffix("Info")
        return {key: value for key, value in entry.items() if value is not None}

    def _device_entry(self, info):
        names = ("name", "friendly_name", "mac_address", "model", "manufacturer")
        return {name: value for name in names if (value := self._safe_value(getattr(info, name, None))) is not None}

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
            try:
                client = await self._new_client()
                callback = lambda connected: (not connected and not self._retired and session == self._session and disconnected.set())
                setter = getattr(client, "set_connection_state_callback", None)
                if setter: setter(callback)
                await asyncio.wait_for(client.connect(login=True), self._settings["timeout_seconds"])
                info = await asyncio.wait_for(client.device_info(), self._settings["timeout_seconds"])
                entities = await asyncio.wait_for(client.list_entities_services(), self._settings["timeout_seconds"])
                if self._retired or session != self._session: continue
                self._device_info = self._device_entry(info)
                self._inventory = tuple(self._inventory_entry(entity) for entity in list(entities)[:_MAX_ENTITIES])
                def state_callback(_state):
                    # Initial and later state frames are intentionally ignored in 05A.
                    if self._retired or session != self._session: return
                client.subscribe_states(state_callback)
                self._connection, self._error = PhysicalConnection.CONNECTED, None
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
                logger.debug("ESPHome connection failed provider=%s reason=%s", self.provider_id, code)
            finally:
                if client is not None: await self._disconnect(client)
            if self._retired or self._stop.is_set(): break
            self._reconnecting = True
            await asyncio.sleep(min(self._settings["retry_max_seconds"], delay * self._jitter(.8, 1.2)))
            delay = min(self._settings["retry_max_seconds"], delay * 2)
