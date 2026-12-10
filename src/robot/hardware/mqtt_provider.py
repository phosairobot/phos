# SPDX-License-Identifier: Apache-2.0
"""Optional, observation-only MQTT provider; no broker is required by PHOS."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import ssl
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from robot.physical import (
    MEASUREMENT_UNITS,
    ObservationKind,
    ObservationStatus,
    PhysicalConnection,
    PhysicalObservation,
    PhysicalProviderError,
    PhysicalProviderStatus,
    PhysicalSource,
)

_MAX_PAYLOAD = 4096
_MAX_QUEUE = 128
logger = logging.getLogger(__name__)


class _CleanReconnect(Exception):
    """Reconnect with a clean session to remove unverified subscriptions."""


def _field(document, path):
    value = document
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise ValueError("missing_field")
        value = value[part]
    return value


def _optional_field(document, path):
    try:
        return _field(document, path)
    except ValueError:
        return None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


class MqttPhysicalProvider:
    """One broker; all live observations pass through the supplied ingress sink."""

    def __init__(
        self,
        core,
        settings,
        *,
        secrets_factory,
        base_dir,
        client_factory=None,
        clock=time.monotonic,
        jitter=random.uniform,
        generation=1,
        require_review_token=False,
    ):
        self._core, self._settings = core, settings
        self._generation = generation
        self._retired = False
        self._discovery_reconciling = False
        import uuid
        self.review_token = uuid.uuid4().hex
        self.requires_review_token = require_review_token or any(
            a.get("invalidated") for a in settings.get("discovery_approvals", []))
        self._provider_id = settings["id"]
        self._secrets_factory, self._base_dir = secrets_factory, Path(base_dir)
        self._factory, self._clock, self._jitter = client_factory, clock, jitter
        self._task = None
        self._sink = None
        self._connection = PhysicalConnection.DISCONNECTED
        self._error = None
        self._sources = {
            item["id"]: {"mapping": item, "last": None, "availability": "unknown"}
            for item in settings["sources"]
        }
        self._manual_ids = frozenset(self._sources)
        self._approvals = {
            a["candidate_id"]: a for a in settings.get("discovery_approvals", [])
        }
        self._invalidated = {
            cid
            for cid, approval in self._approvals.items()
            if approval.get("invalidated")
        }
        self._invalidation_handler = None
        self._esphome_announcement_handler = None
        self._invalidation_failures = set()
        self._invalidation_retry_after = {}
        self._runtime_status = {
            key: (
                "reapproval_required"
                if key in self._invalidated
                else "pending_activation"
            )
            for key in self._approvals
        }
        self._message_lock = None
        self._loop = None
        self._client_session = None
        self._reconcile_requested = None
        self._reconcile_complete = None
        self._connected_at = None
        self._attempts = self._accepted = self._rejected = self._retained = 0
        self._active_topics = ()
        self._discovery = settings.get(
            "discovery", {"enabled": False, "prefix": "homeassistant"}
        )
        self._candidates = {}
        self._candidate_edits = {}
        self._candidate_rejections = set()
        self._discovery_lock = threading.Lock()
        self._discovery_rejected = 0
        self._discovery_error = None

    @property
    def provider_id(self):
        return self._provider_id

    @property
    def retired(self):
        return self._retired

    def external_observation_state(self, source_id):
        """Read-only authorization/freshness state for semantic consumers."""
        if self._retired or not isinstance(source_id, str):
            logger.debug("PHOS external source excluded provider=%s source=%s reason=retired_or_invalid", self.provider_id, source_id)
            return None
        prefix = self.provider_id + "/"
        if not source_id.startswith(prefix):
            logger.debug("PHOS external source excluded provider=%s source=%s reason=provider_mismatch", self.provider_id, source_id)
            return None
        source = self._sources.get(source_id[len(prefix):])
        if source is None:
            logger.debug("PHOS external source excluded provider=%s source=%s reason=source_missing active_sources=%s",
                         self.provider_id, source_id, tuple(self._sources))
            return None
        mapping = source["mapping"]
        display_name = next((a.get("display_name") for a in self._approvals.values()
                             if a.get("mapping", {}).get("id") == mapping.get("id")), None)
        return {"authorized": True, "provider_type": "mqtt", "availability": source["availability"],
                "stale_after_seconds": mapping.get("stale_after_seconds"), "display_name": display_name}

    @property
    def configuration(self):
        from copy import deepcopy
        settings = deepcopy(self._settings)
        if "discovery_approvals" in settings or self._approvals:
            settings["discovery_approvals"] = [
                dict(approval, invalidated=True) if cid in self._invalidated else deepcopy(approval)
                for cid, approval in tuple(self._approvals.items())]
        return settings

    def retirement_configuration(self):
        if self._discovery_reconciling:
            # Announcement processing may be awaiting persistence or may have
            # updated several components but not reconciled each approval yet.
            self._invalidated.update(self._approvals)
        return self.configuration

    def retire(self):
        """Fence callbacks before asynchronous connection cleanup begins."""
        self._retired = True

    async def start(self, sink):
        if self._retired:
            raise RuntimeError("provider_retired")
        if self._task is not None and not self._task.done():
            return
        self._sink = sink
        self._loop = asyncio.get_running_loop()
        self._message_lock = asyncio.Lock()
        self._reconcile_requested = asyncio.Event()
        self._reconcile_complete = asyncio.Event()
        self._task = self._core.tasks.create(
            self._run(), name=f"mqtt:{self.provider_id}"
        )

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        self._connection, self._active_topics, self._sink = (
            PhysicalConnection.DISCONNECTED,
            (),
            None,
        )
        for source in self._sources.values():
            source["availability"] = "unknown"

    def _source_status(self, source):
        if self._connection is not PhysicalConnection.CONNECTED:
            return "unavailable"
        if source["availability"] == "offline":
            return "unavailable"
        if source["last"] is None:
            return "unknown"
        if self._clock() - source["last"] >= source["mapping"]["stale_after_seconds"]:
            return "stale"
        return "available"

    def snapshot(self):
        sources = tuple(
            PhysicalSource(
                f"{self.provider_id}/{source['mapping']['id']}",
                (source["mapping"]["quantity"],),
                (
                    None
                    if self._source_status(source) == "unknown"
                    else self._source_status(source) == "available"
                ),
            )
            for source in self._sources.values()
        )
        return PhysicalProviderStatus(
            self.provider_id,
            self._connection,
            self._connection is PhysicalConnection.CONNECTED,
            generation=self._generation,
            capabilities=tuple(x.quantities[0] for x in sources),
            sources=sources,
            error=self._error,
        )

    def diagnostics(self):
        with self._discovery_lock:
            discovery_count = len(self._candidates)
            compatible_count = sum(
                c.mapping is not None for c in self._candidates.values()
            )
        return {
            "connection": self._connection.value,
            "last_connected_at": self._connected_at,
            "reconnection_attempts": self._attempts,
            "active_subscription_count": len(self._active_topics),
            "approved_source_count": len(self._sources),
            "accepted": self._accepted,
            "rejected": self._rejected,
            "retained_withheld": self._retained,
            "last_error": self._error.code if self._error else None,
            "discovery_enabled": self._discovery["enabled"],
            "discovery_candidates": discovery_count,
            "discovery_compatible": compatible_count,
            "discovery_rejected": self._discovery_rejected,
            "discovery_last_error": self._discovery_error,
            "sources": {
                sid: self._source_status(source)
                for sid, source in self._sources.items()
            },
        }

    def discovery_candidates(self):
        """Return a detached bounded snapshot; candidates have no authority."""
        from dataclasses import asdict
        from robot.mqtt_discovery import candidate_revision

        with self._discovery_lock:
            return [
                {
                    **asdict(candidate),
                    "revision": candidate_revision(candidate),
                    "provider_token": self.review_token,
                    "edit": self._candidate_edits.get(candidate.candidate_id),
                    "rejected": candidate.candidate_id in self._candidate_rejections,
                }
                for candidate in self._candidates.values()
            ]

    def discovery_runtime_status(self, candidate_id):
        return self._runtime_status.get(candidate_id, "pending_activation")

    def set_invalidation_handler(self, handler):
        self._invalidation_handler = handler

    def set_esphome_announcement_handler(self, handler):
        self._esphome_announcement_handler = handler

    def discovery_runtime_info(self, candidate_id):
        source = self._sources.get("discovery-" + candidate_id)
        freshness = "unknown"
        if source is not None and source["last"] is not None:
            freshness = (
                "stale"
                if self._clock() - source["last"]
                >= source["mapping"]["stale_after_seconds"]
                else "fresh"
            )
        return {
            "connection": self._connection.value,
            "availability": source["availability"] if source is not None else "unknown",
            "freshness": freshness,
        }

    def mark_discovery_pending(self, candidate_id):
        self._runtime_status[candidate_id] = "pending_activation"

    async def _activate_discovery_runtime(self, approval):
        """Authorize one persisted discovery mapping in the live provider.

        This is deliberately narrower than a configuration reload: candidate
        revision validation, source ownership and subscriptions stay in this
        provider's event loop.  Adding topics uses the existing connection;
        only removal retains the conservative clean-session reconciliation.
        """
        from robot.mqtt_discovery import candidate_revision

        if self._retired:
            return "reapproval_required"
        candidate_id = approval["candidate_id"]
        async with self._message_lock:
            with self._discovery_lock:
                candidate = self._candidates.get(candidate_id)
            if candidate is None or candidate_revision(candidate) != approval["revision"]:
                self._runtime_status[candidate_id] = "pending_activation"
                return "pending_activation"
            if candidate.config_topic != approval["config_topic"]:
                self._runtime_status[candidate_id] = "reapproval_required"
                return "reapproval_required"
            if approval.get("invalidated"):
                return "reapproval_required"
            # Only the application review transaction calls this operation.
            # A fresh explicit approval supersedes the old invalidation fence.
            self._invalidated.discard(candidate_id)
            self._invalidation_failures.discard(candidate_id)
            self._invalidation_retry_after.pop(candidate_id, None)
            self._approvals[candidate_id] = approval
            self._runtime_status[candidate_id] = "activating"
            if self._client_session is None:
                self._runtime_status[candidate_id] = "pending_activation"
                return "pending_activation"
            self._sources["discovery-" + candidate_id] = {
                "mapping": approval["mapping"], "last": None, "availability": "unknown",
            }
            try:
                reconnect = await self._reconcile_topics()
            except Exception:
                self._sources.pop("discovery-" + candidate_id, None)
                self._runtime_status[candidate_id] = "activation_failed"
                return "activation_failed"
            if reconnect:
                self._runtime_status[candidate_id] = "reconciliation_pending"
                return "reconciliation_pending"
            self._runtime_status[candidate_id] = "active"
            return "active"

    def activate_discovery_runtime(self, approval):
        """Activate a persisted approval without restarting PHOS.

        The admin/application service calls this from its service thread, so
        scheduling onto the provider loop cannot block asyncio or create a
        second provider lifecycle.
        """
        if self._retired:
            return "reapproval_required"
        if not isinstance(approval, dict):
            raise ValueError("invalid_approval")
        candidate_id = approval.get("candidate_id")
        if not isinstance(candidate_id, str):
            raise ValueError("invalid_approval")
        if self._loop is None or not self._loop.is_running() or self._message_lock is None:
            self._approvals[candidate_id] = approval
            self._runtime_status[candidate_id] = "pending_activation"
            return "pending_activation"
        future = asyncio.run_coroutine_threadsafe(
            self._activate_discovery_runtime(approval), self._loop
        )
        try:
            return future.result(timeout=10)
        except Exception:
            future.cancel()
            raise

    async def _revoke_runtime(self, candidate_id):
        async with self._message_lock:
            known = (
                candidate_id in self._approvals
                or candidate_id in self._candidates
                or candidate_id in self._runtime_status
            )
            self._approvals.pop(candidate_id, None)
            self._invalidated.discard(candidate_id)
            self._invalidation_failures.discard(candidate_id)
            self._invalidation_retry_after.pop(candidate_id, None)
            if known:
                self._runtime_status[candidate_id] = "reconciliation_pending"
            self._sources.pop("discovery-" + candidate_id, None)
            reconnect = await self._reconcile_topics()
            disconnected = self._client_session is None
        if disconnected:
            raise RuntimeError("broker_reconciliation_pending")
        if reconnect:
            await asyncio.wait_for(self._reconcile_complete.wait(), timeout=8)
        if known:
            self._runtime_status[candidate_id] = "revoked"

    def revoke_discovery_runtime(self, candidate_id):
        """Wait for any in-flight observation before confirming revocation."""
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is self._loop and running_loop is not None:
            raise RuntimeError("runtime_deactivation_requires_service_thread")
        if self._loop is None or not self._loop.is_running():
            known = (
                candidate_id in self._approvals
                or candidate_id in self._candidates
                or candidate_id in self._runtime_status
            )
            self._approvals.pop(candidate_id, None)
            self._invalidated.discard(candidate_id)
            self._invalidation_failures.discard(candidate_id)
            self._invalidation_retry_after.pop(candidate_id, None)
            self._sources.pop("discovery-" + candidate_id, None)
            if known:
                self._runtime_status[candidate_id] = "revoked"
            return
        future = asyncio.run_coroutine_threadsafe(
            self._revoke_runtime(candidate_id), self._loop
        )
        try:
            future.result(timeout=10)
        except Exception:
            future.cancel()
            raise

    async def _reconcile_topics(self):
        client = self._client_session
        if client is None:
            return False
        desired = {source["mapping"]["topic"] for source in self._sources.values()}
        desired.update(
            source["mapping"]["availability_topic"]
            for source in self._sources.values()
            if source["mapping"].get("availability_topic")
        )
        if self._discovery["enabled"]:
            prefix = self._discovery["prefix"]
            desired.update(
                f"{prefix}/{component}/{suffix}/config"
                for component in ("sensor", "binary_sensor", "device")
                for suffix in ("+", "+/+")
            )
        if self._discovery.get("esphome_announcements", False):
            desired.add("esphome/discover/+")
        current = set(self._active_topics)
        for topic in sorted(desired - current):
            result = await client.subscribe(topic, qos=self._settings["qos"])
            if result and any(
                getattr(code, "is_failure", False)
                or (type(code) is int and code >= 128)
                for code in result
            ):
                raise RuntimeError("subscription_rejected")
            current.add(topic)
            self._active_topics = tuple(sorted(current))
        if current - desired:
            # aiomqtt 2.x does not expose MQTT 5 UNSUBACK reason codes.
            # Rebuild a clean session rather than assume removal succeeded.
            self._reconcile_complete.clear()
            self._reconcile_requested.set()
            self._connection = PhysicalConnection.CONNECTING
            return True
        return False

    async def _reconcile_discovery(self, topic, withdrawn=()):
        from robot.mqtt_discovery import candidate_revision

        with self._discovery_lock:
            candidates = dict(self._candidates)
        for cid, approval in self._approvals.items():
            if approval["config_topic"] != topic:
                continue
            candidate = candidates.get(cid)
            sid = "discovery-" + cid
            if candidate is None and cid not in withdrawn:
                self._sources.pop(sid, None)
                self._runtime_status[cid] = (
                    "invalidation_persistence_failed"
                    if cid in self._invalidation_failures
                    else "reapproval_required"
                    if cid in self._invalidated
                    else "pending_review"
                )
            elif (
                cid in withdrawn
                or cid in self._invalidated
                or candidate_revision(candidate) != approval["revision"]
            ):
                self._sources.pop(sid, None)
                needs_persistence = (
                    cid not in self._invalidated or cid in self._invalidation_failures
                )
                if needs_persistence:
                    self._invalidated.add(cid)
                    if self._clock() < self._invalidation_retry_after.get(cid, 0):
                        self._runtime_status[cid] = "invalidation_persistence_failed"
                        continue
                    try:
                        if self._invalidation_handler is None:
                            raise RuntimeError("configuration_unavailable")
                        await asyncio.to_thread(
                            self._invalidation_handler,
                            self.provider_id,
                            cid,
                            approval["revision"],
                        )
                    except Exception:
                        self._invalidation_failures.add(cid)
                        self._invalidation_retry_after[cid] = self._clock() + 5
                        self._runtime_status[cid] = "invalidation_persistence_failed"
                        continue
                    self._invalidation_failures.discard(cid)
                    self._invalidation_retry_after.pop(cid, None)
                self._runtime_status[cid] = "reapproval_required"
            else:
                self._sources[sid] = self._sources.get(sid) or {
                    "mapping": approval["mapping"],
                    "last": None,
                    "availability": "unknown",
                }
                self._runtime_status[cid] = "pending_activation"
        try:
            reconnect = await self._reconcile_topics()
        except Exception:
            for cid, approval in self._approvals.items():
                if approval["config_topic"] == topic:
                    self._sources.pop("discovery-" + cid, None)
                    self._runtime_status[cid] = "activation_failed"
            raise
        if reconnect:
            return
        for cid, approval in self._approvals.items():
            if (
                approval["config_topic"] == topic
                and "discovery-" + cid in self._sources
            ):
                self._runtime_status[cid] = "active"

    def review_discovery_candidate(self, candidate_id, revision, operation):
        """Run a review transaction while announcements cannot change its revision."""
        from dataclasses import asdict
        from robot.mqtt_discovery import candidate_revision

        with self._discovery_lock:
            candidate = self._candidates.get(candidate_id)
            if candidate is None:
                raise ValueError("candidate_not_found")
            if revision != candidate_revision(candidate):
                raise ValueError("stale_revision")
            return operation(asdict(candidate), self._candidate_edits.get(candidate_id))

    def edit_discovery_candidate(self, candidate_id, revision, edit):
        def apply(_candidate, _current):
            self._candidate_edits[candidate_id] = edit
            self._candidate_rejections.discard(candidate_id)

        return self.review_discovery_candidate(candidate_id, revision, apply)

    def reject_discovery_candidate(self, candidate_id, revision):
        def apply(_candidate, _current):
            self._candidate_rejections.add(candidate_id)
            self._candidate_edits.pop(candidate_id, None)

        return self.review_discovery_candidate(candidate_id, revision, apply)

    def delete_discovery_candidate(self, candidate_id, revision, before_delete=None):
        """Forget an unapproved candidate locally; never publish to MQTT.

        A retained configuration announcement remains broker-owned and can be
        collected again on a later delivery. Approved candidates must use the
        established revocation path first so persistence, ingress fencing, and
        subscription reconciliation remain authoritative.
        """
        def apply(_candidate, _current):
            if candidate_id in self._approvals:
                raise ValueError("candidate_approved")
            if before_delete is not None:
                before_delete()
            self._candidates.pop(candidate_id, None)
            self._candidate_edits.pop(candidate_id, None)
            self._candidate_rejections.discard(candidate_id)
            self._runtime_status.pop(candidate_id, None)

        return self.review_discovery_candidate(candidate_id, revision, apply)

    def _discovery_message(self, topic, payload):
        from robot.mqtt_discovery import DiscoveryError, parse_discovery

        # An empty retained configuration payload is MQTT's deletion signal.
        # It must reach reconciliation even though it is not a parseable
        # announcement: otherwise an approved source can lose its row while
        # retaining runtime authorization and subscriptions.
        if payload == b"":
            with self._discovery_lock:
                removed = {
                    key for key, value in self._candidates.items()
                    if value.config_topic == topic
                }
                self._candidates = {
                    key: value for key, value in self._candidates.items()
                    if value.config_topic != topic
                }
                for key in removed:
                    self._candidate_edits.pop(key, None)
                    self._candidate_rejections.discard(key)
                    if key not in self._approvals:
                        self._runtime_status.pop(key, None)
                return {
                    cid for cid, approval in self._approvals.items()
                    if approval["config_topic"] == topic
                }

        try:
            candidates = parse_discovery(
                self.provider_id, self._discovery["prefix"], topic, payload
            )
        except DiscoveryError as error:
            with self._discovery_lock:
                self._discovery_rejected += 1
                self._discovery_error = str(error)
                removed = {
                    key
                    for key, value in self._candidates.items()
                    if value.config_topic == topic
                }
                self._candidates = {
                    key: value
                    for key, value in self._candidates.items()
                    if value.config_topic != topic
                }
                for key in removed:
                    self._candidate_edits.pop(key, None)
                    if key not in self._approvals:
                        self._runtime_status.pop(key, None)
            return set()
        with self._discovery_lock:
            withdrawn = set()
            for candidate in candidates:
                if candidate.diagnostic == "component_removed":
                    withdrawn.add(candidate.candidate_id)
                    self._candidates.pop(candidate.candidate_id, None)
                    self._candidate_edits.pop(candidate.candidate_id, None)
                    self._candidate_rejections.discard(candidate.candidate_id)
                    if candidate.candidate_id not in self._approvals:
                        self._runtime_status.pop(candidate.candidate_id, None)
                elif (
                    candidate.candidate_id in self._candidates
                    or len(self._candidates) < 128
                ):
                    old = self._candidates.get(candidate.candidate_id)
                    if old is not None:
                        from robot.mqtt_discovery import candidate_revision

                        if candidate_revision(old) != candidate_revision(candidate):
                            self._candidate_edits.pop(candidate.candidate_id, None)
                    self._candidates[candidate.candidate_id] = candidate
                else:
                    self._discovery_rejected += 1
                    self._discovery_error = "candidate_capacity"
            return withdrawn

    def _prepare_security(self):
        refs = (self._settings["username_ref"], self._settings["password_ref"])
        username = password = None
        if any(refs):
            service = self._secrets_factory()
            username, password = (
                service.get_secret(ref) if ref else None for ref in refs
            )
            if any(
                ref and value is None for ref, value in zip(refs, (username, password))
            ):
                raise RuntimeError("missing_credential")
        tls_settings = self._settings["tls"]
        context = None
        if tls_settings["enabled"]:
            ca = tls_settings["ca_file"]
            path = (self._base_dir / ca).resolve() if ca else None
            context = ssl.create_default_context(cafile=str(path) if path else None)
        return username, password, context

    async def _client(self):
        if self._factory is not None:
            return self._factory(self._settings)
        try:
            import aiomqtt
        except ImportError:
            raise RuntimeError("missing_dependency") from None
        username, password, context = await asyncio.to_thread(self._prepare_security)
        # The MQTT library may include broker-provided text in its logs.
        # Suppress it at the adapter and expose only our bounded error codes.
        logger = logging.Logger("robot.mqtt.client", level=logging.CRITICAL + 1)
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
        protocol = (
            aiomqtt.ProtocolVersion.V5
            if self._settings["protocol"] == "5"
            else aiomqtt.ProtocolVersion.V311
        )
        return aiomqtt.Client(
            self._settings["host"],
            self._settings["port"],
            username=username,
            password=password,
            identifier=self._settings["client_id"],
            protocol=protocol,
            **(
                {"clean_start": True}
                if self._settings["protocol"] == "5"
                else {"clean_session": True}
            ),
            tls_context=context,
            keepalive=self._settings["keepalive"],
            timeout=self._settings["timeout_seconds"],
            max_queued_incoming_messages=getattr(self, "_max_queued_incoming_messages", _MAX_QUEUE),
            logger=logger,
        )

    async def test_connection(self):
        """Perform a bounded MQTT handshake without subscriptions or publishing.

        A unique diagnostic client ID prevents evicting the production session.
        This object must be a separate diagnostic provider, never the live one.
        """
        import uuid
        self._settings = dict(self._settings, client_id="phos-test-" + uuid.uuid4().hex[:12])
        async def handshake():
            client = await self._client()
            async with client:
                return {"status": "connected"}
        try:
            return await asyncio.wait_for(handshake(), 5)
        except Exception as error:
            chain, current = [], error
            while current is not None and len(chain) < 8:
                chain.append(current)
                current = current.__cause__ or current.__context__
            code = getattr(getattr(error, "rc", None), "value", getattr(error, "rc", None))
            if any(isinstance(e, ssl.SSLError) for e in chain):
                status = "tls_verification_failed"
            elif code in (4, 5, 134, 135):
                status = "authentication_failed"
            elif any(isinstance(e, (asyncio.TimeoutError, TimeoutError)) for e in chain):
                status = "timeout"
            elif any(isinstance(e, ConnectionRefusedError) for e in chain) or type(error).__name__ == "MqttConnectError":
                status = "connection_refused"
            elif isinstance(error, RuntimeError) and str(error) == "missing_dependency":
                status = "dependency_unavailable"
            elif isinstance(error, (FileNotFoundError, ValueError)) or (isinstance(error, RuntimeError) and str(error) == "missing_credential"):
                status = "invalid_configuration"
            else:
                status = "connection_failed"
            return {"status": status}

    async def _run(self):
        delay = self._settings["retry_initial_seconds"]
        while True:
            self._connection = PhysicalConnection.CONNECTING
            try:
                client = await self._client()
                async with client:
                    topics = {
                        source["mapping"]["topic"] for source in self._sources.values()
                    }
                    topics.update(
                        source["mapping"]["availability_topic"]
                        for source in self._sources.values()
                        if source["mapping"].get("availability_topic")
                    )
                    if self._discovery["enabled"]:
                        prefix = self._discovery["prefix"]
                        for component in ("sensor", "binary_sensor", "device"):
                            topics.add(f"{prefix}/{component}/+/config")
                            topics.add(f"{prefix}/{component}/+/+/config")
                    if self._discovery.get("esphome_announcements", False):
                        topics.add("esphome/discover/+")
                    for topic in sorted(topics):
                        result = await client.subscribe(
                            topic, qos=self._settings["qos"]
                        )
                        if result and any(
                            getattr(code, "is_failure", False)
                            or (type(code) is int and code >= 128)
                            for code in result
                        ):
                            raise RuntimeError("subscription_rejected")
                    self._active_topics = tuple(sorted(topics))
                    self._client_session = client
                    self._connection = PhysicalConnection.CONNECTED
                    self._connected_at = datetime.now(timezone.utc).isoformat()
                    self._error = None
                    self._reconcile_requested.clear()
                    self._reconcile_complete.set()
                    for cid, status in tuple(self._runtime_status.items()):
                        if (
                            status == "reconciliation_pending"
                            and cid not in self._approvals
                        ):
                            self._runtime_status[cid] = "revoked"
                    messages = client.messages.__aiter__()
                    while True:
                        receive = asyncio.ensure_future(messages.__anext__())
                        wake = asyncio.create_task(self._reconcile_requested.wait())
                        try:
                            done, _ = await asyncio.wait(
                                (receive, wake), return_when=asyncio.FIRST_COMPLETED
                            )
                            if wake in done:
                                raise _CleanReconnect()
                            try:
                                message = receive.result()
                            except StopAsyncIteration:
                                raise OSError("connection ended") from None
                        finally:
                            for task in (receive, wake):
                                if not task.done():
                                    task.cancel()
                            await asyncio.gather(receive, wake, return_exceptions=True)
                        previous_count = self._accepted
                        async with self._message_lock:
                            await self._message(message)
                        if self._reconcile_requested.is_set():
                            raise _CleanReconnect()
                        if self._accepted > previous_count:
                            delay = self._settings["retry_initial_seconds"]
            except asyncio.CancelledError:
                raise
            except _CleanReconnect:
                delay = self._settings["retry_initial_seconds"]
                continue
            except Exception as error:
                was_connected = self._connection is PhysicalConnection.CONNECTED
                category = (
                    str(error)
                    if isinstance(error, RuntimeError)
                    and str(error)
                    in {
                        "missing_dependency",
                        "missing_credential",
                        "subscription_rejected",
                    }
                    else "connection_failed"
                )
                if isinstance(error, ssl.SSLError):
                    category = "tls_failed"
                elif type(error).__name__ == "MqttConnectError":
                    rc = getattr(error, "rc", None)
                    code = getattr(rc, "value", rc)
                    if code in (4, 5, 134, 135):
                        category = "authentication_failed"
                self._error = PhysicalProviderError(
                    category,
                    retryable=category
                    not in {"missing_dependency", "missing_credential"},
                )
                self._attempts += 1
                self._connection = PhysicalConnection.DISCONNECTED
                if was_connected:
                    for source in self._sources.values():
                        try:
                            await self._availability(
                                source["mapping"], ObservationStatus.UNAVAILABLE
                            )
                        except Exception:
                            # An observer must not prevent this provider from reconnecting.
                            pass
            finally:
                self._connection = PhysicalConnection.DISCONNECTED
                self._client_session = None
                self._active_topics = ()
                for sid in tuple(self._sources):
                    if sid not in self._manual_ids:
                        self._sources.pop(sid, None)
                for cid in self._approvals:
                    if self._runtime_status.get(cid) not in {
                        "activation_failed",
                        "invalidation_persistence_failed",
                    }:
                        self._runtime_status[cid] = (
                            "reapproval_required"
                            if cid in self._invalidated
                            else "pending_activation"
                        )
                with self._discovery_lock:
                    self._candidates.clear()
                    self._candidate_edits.clear()
                    self._candidate_rejections.clear()
                for cid in tuple(self._runtime_status):
                    if (
                        cid not in self._approvals
                        and self._runtime_status[cid] != "reconciliation_pending"
                    ):
                        self._runtime_status.pop(cid, None)
                for source in self._sources.values():
                    source["availability"] = "unknown"
                    source["last"] = None
            if self._error is not None and not self._error.retryable:
                await asyncio.Event().wait()
            await asyncio.sleep(
                min(self._settings["retry_max_seconds"], delay * self._jitter(0.8, 1.2))
            )
            delay = min(self._settings["retry_max_seconds"], delay * 2)

    async def _message(self, message):
        if self._retired:
            return
        topic, payload, retained = (
            str(message.topic),
            message.payload,
            bool(message.retain),
        )
        if (self._discovery.get("esphome_announcements", False)
                and topic.startswith("esphome/discover/") and topic.count("/") == 2):
            if self._esphome_announcement_handler is not None:
                try:
                    self._esphome_announcement_handler(self.provider_id, topic, payload, retained)
                except Exception:
                    logger.debug("ESPHome MQTT announcement rejected provider=%s", self.provider_id)
            return
        discovery_prefix = self._discovery["prefix"] + "/"
        discovery_tail = (
            topic[len(discovery_prefix) :].split("/")
            if topic.startswith(discovery_prefix)
            else []
        )
        if (
            self._discovery["enabled"]
            and len(discovery_tail) in (3, 4)
            and discovery_tail[0] in {"sensor", "binary_sensor", "device"}
            and discovery_tail[-1] == "config"
        ):
            # Approval persistence holds the candidate lock in the service
            # thread; do not block the provider event loop while it completes.
            self._discovery_reconciling = True
            try:
                withdrawn = await asyncio.to_thread(self._discovery_message, topic, payload)
                await self._reconcile_discovery(topic, withdrawn)
            finally:
                self._discovery_reconciling = False
            return
        if not isinstance(payload, bytes) or len(payload) > _MAX_PAYLOAD:
            self._rejected += 1
            return
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            self._rejected += 1
            return
        for source in self._sources.values():
            mapping = source["mapping"]
            if topic == mapping.get("availability_topic"):
                if text == mapping["unavailable_payload"]:
                    source["availability"], source["last"] = "offline", None
                    await self._availability(mapping, ObservationStatus.UNAVAILABLE)
                elif text == mapping["available_payload"]:
                    source["availability"] = "unknown" if retained else "online"
                else:
                    self._rejected += 1
                continue
            if topic != mapping["topic"]:
                continue
            if retained:
                self._retained += 1
                logger.debug("PHOS MQTT observation rejected provider=%s source=%s reason=retained_measurement",
                             self.provider_id, mapping["id"])
                continue
            if source["availability"] == "offline":
                self._rejected += 1
                logger.debug("PHOS MQTT observation rejected provider=%s source=%s reason=offline",
                             self.provider_id, mapping["id"])
                continue
            try:
                if mapping["format"] == "json":
                    data = json.loads(
                        text,
                        object_pairs_hook=_unique_object,
                        parse_constant=lambda _value: (_ for _ in ()).throw(
                            ValueError("nonfinite")
                        ),
                    )
                    if not isinstance(data, dict):
                        raise ValueError("not_object")
                    raw = _field(data, mapping["field"])
                else:
                    data, raw = None, text.strip()
                quantity = mapping["quantity"]
                if quantity in MEASUREMENT_UNITS:
                    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
                        raise ValueError("not_numeric")
                    value = float(raw)
                else:
                    key = str(raw).lower() if isinstance(raw, bool) else str(raw)
                    value = mapping["value_map"][key]
                upstream = (
                    _optional_field(data, mapping["upstream_id_field"])
                    if mapping.get("upstream_id_field")
                    else None
                )
                observed = (
                    _optional_field(data, mapping["timestamp_field"])
                    if mapping.get("timestamp_field")
                    else None
                )
                if upstream is not None and not isinstance(upstream, str):
                    raise ValueError("invalid_identity")
                if observed is not None and not isinstance(observed, str):
                    raise ValueError("invalid_timestamp")
                clock_domain = (
                    mapping.get("clock_domain") if observed is not None else None
                )
                item = PhysicalObservation(
                    self.provider_id,
                    f"{self.provider_id}/{mapping['id']}",
                    self._generation,
                    ObservationKind.MEASUREMENT,
                    {"quantity": quantity, "value": value, "unit": mapping["unit"]},
                    device_id=mapping.get("device_id"),
                    entity_id=mapping.get("entity_id"),
                    status=ObservationStatus.AVAILABLE,
                    observed_at=observed,
                    clock_domain=clock_domain,
                    source_time_reliable=clock_domain is not None,
                    upstream_id=upstream,
                    provenance=("mqtt",),
                    limitations=(() if upstream else ("no_upstream_identity",)),
                )
                result = await self._sink(item)
                if result.accepted:
                    self._accepted += 1
                    source["last"], source["availability"] = self._clock(), "online"
                    logger.debug("PHOS MQTT observation accepted provider=%s source=%s quantity=%s",
                                 self.provider_id, mapping["id"], quantity)
                else:
                    self._rejected += 1
                    logger.debug("PHOS MQTT observation rejected provider=%s source=%s reason=%s",
                                 self.provider_id, mapping["id"], result.code)
            except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
                self._rejected += 1

    async def _availability(self, mapping, status):
        if self._retired:
            return
        item = PhysicalObservation(
            self.provider_id,
            f"{self.provider_id}/{mapping['id']}",
            self._generation,
            ObservationKind.MEASUREMENT,
            {
                "quantity": mapping["quantity"],
                "value": None,
                "unit": MEASUREMENT_UNITS.get(mapping["quantity"]),
            },
            device_id=mapping.get("device_id"),
            entity_id=mapping.get("entity_id"),
            status=status,
            provenance=("mqtt",),
        )
        await self._sink(item)
