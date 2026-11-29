"""Bounded optional mDNS discovery for ESPHome Native API metadata."""
from __future__ import annotations
import asyncio

SERVICE_TYPE = "_esphomelib._tcp.local."

class MdnsDiscovery:
    def __init__(self, registry, *, timeout_seconds=30):
        self._registry, self._timeout = registry, timeout_seconds
        self._task = self._stop = self._browser = self._zeroconf = None
        self._status = {"state": "idle", "error": None}
        self._generation = 0

    def status(self): return dict(self._status)

    async def start(self, scanner_factory=None, *, timeout_seconds=None):
        if self._task and not self._task.done(): raise ValueError("already_running")
        duration = self._timeout if timeout_seconds is None else timeout_seconds
        if type(duration) not in (int, float) or not 0 < duration <= 30:
            raise ValueError("invalid_timeout")
        self._generation += 1
        generation = self._generation
        self._stop, self._status = asyncio.Event(), {"state": "running", "error": None}
        async def run():
            try:
                if scanner_factory:
                    self._browser = await scanner_factory(lambda *args: self._on_service(*args, generation=generation))
                else:
                    from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf
                    self._zeroconf = AsyncZeroconf()
                    def callback(*args):
                        asyncio.create_task(self._on_service(*args, generation=generation))
                    self._browser = AsyncServiceBrowser(self._zeroconf.zeroconf, SERVICE_TYPE, handlers=[callback])
                await asyncio.wait_for(self._stop.wait(), duration)
                self._status = {"state": "stopped", "error": None}
            except asyncio.TimeoutError: self._status = {"state": "completed", "error": None}
            except ImportError: self._status = {"state": "unavailable", "error": "dependency_unavailable"}
            except Exception: self._status = {"state": "failed", "error": "discovery_failed"}
            finally:
                for item in (self._browser, self._zeroconf):
                    close = getattr(item, "async_cancel", None) or getattr(item, "async_close", None)
                    if close:
                        result = close()
                        if hasattr(result, "__await__"): await result
        self._task = asyncio.create_task(run(), name="esphome-mdns-discovery")
        return self.status()

    async def stop(self):
        if self._stop: self._stop.set()
        if self._task: await asyncio.gather(self._task, return_exceptions=True)
        return self.status()

    async def _on_service(self, zeroconf, service_type, name, state_change=None, *, generation=None):
        if generation is not None and generation != self._generation: return
        if not self._task or self._task.done() or self._status["state"] != "running": return
        if getattr(state_change, "name", "").lower() == "removed": return
        try:
            info = await zeroconf.async_get_service_info(service_type, name) if hasattr(zeroconf, "async_get_service_info") else None
            if info is None: return
            addresses = info.parsed_addresses() if hasattr(info, "parsed_addresses") else []
            if not addresses: return
            props = {str(k, "utf-8") if isinstance(k, bytes) else str(k): str(v, "utf-8") if isinstance(v, bytes) else str(v)
                     for k, v in getattr(info, "properties", {}).items()}
            self._registry.mdns({"host": addresses[0], "port": getattr(info, "port", 6053),
                                 "display_name": props.get("friendly_name") or props.get("name"),
                                 "device_id": props.get("mac") or props.get("mac_address")})
        except Exception: pass
