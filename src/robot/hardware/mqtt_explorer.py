# SPDX-License-Identifier: Apache-2.0
"""Short-lived, bounded MQTT diagnostics, isolated from physical ingress."""
import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
import json
import math
import re
import time
import uuid

MAX_TOPICS = 64
MAX_PAYLOAD = 1024
MAX_RATE = 10
DURATION = 60
MAX_FILTER = 256


def validate_filter(value, confirm_broad=False):
    if not isinstance(value, str) or not value or len(value.encode('utf-8')) > MAX_FILTER:
        raise ValueError('Enter a topic filter of at most 256 bytes.')
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Topic filter contains invalid characters.')
    levels = value.split('/')
    if any(('#' in x and (x != '#' or i != len(levels)-1)) or ('+' in x and x != '+')
           for i, x in enumerate(levels)):
        raise ValueError('Wildcards must occupy a complete level; # must be last.')
    if all(x in ('+', '#') for x in levels) and not confirm_broad:
        raise ValueError('Confirm unrestricted wildcard inspection before starting.')
    return value


def detect_payload(payload):
    try:
        value = payload.decode('utf-8')
    except UnicodeDecodeError:
        return {'format': 'binary', 'preview': '(non-UTF-8 payload)', 'fields': []}
    fields = []
    try:
        parsed = json.loads(value, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if isinstance(parsed, dict):
            def visit(obj, prefix='', depth=0):
                if depth >= 4:
                    return
                for key, child in obj.items():
                    if len(fields) >= 32:
                        return
                    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
                        continue
                    path = f'{prefix}.{key}' if prefix else key
                    if isinstance(child, dict):
                        visit(child, path, depth + 1)
                    elif isinstance(child, (str, int, float, bool)) or child is None:
                        fields.append(path)
            visit(parsed)
            kind = 'json_object'
        elif isinstance(parsed, bool):
            kind = 'boolean'
        elif type(parsed) in (int, float) and math.isfinite(parsed):
            kind = 'numeric'
        else:
            kind = 'text'
    except (ValueError, TypeError, OverflowError, RecursionError):
        kind = 'text'
    return {'format': kind, 'preview': value, 'fields': fields}


class TopicExplorer:
    """One diagnostic session on the runtime loop; never receives an ingress sink."""
    def __init__(self, core, provider_factory, *, duration=DURATION, clock=time.monotonic):
        self._core, self._factory, self._duration, self._clock = core, provider_factory, duration, clock
        self._task = None
        self._topics = OrderedDict()
        self._state = 'stopped'
        self._error = None
        self._dropped = 0

    async def start(self, broker, topic_filter, confirm_broad=False):
        validate_filter(topic_filter, confirm_broad)
        if self._task is not None and not self._task.done():
            raise ValueError('An inspection is already running. Stop it first.')
        self._topics.clear()
        self._error = None
        self._dropped = 0
        self._state = 'connecting'
        self._task = self._core.tasks.create(self._run(broker, topic_filter), name='mqtt-topic-explorer')
        return self.status()

    async def stop(self):
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._task = None
        self._topics.clear()
        self._state = 'stopped'
        return self.status()

    def status(self):
        return {'state': self._state, 'error': self._error, 'topics': list(self._topics.values()),
                'dropped': self._dropped}

    async def _inspect(self, broker, topic_filter):
        settings = dict(broker, client_id='phos-inspect-' + uuid.uuid4().hex[:12])
        provider = self._factory(settings)
        # Limit the diagnostic client queue independently of production.
        provider._max_queued_incoming_messages = 1
        client = await provider._client()
        async with client:
            result = await client.subscribe(topic_filter, qos=0)
            if result and any(getattr(code, 'is_failure', False) or (type(code) is int and code >= 128) for code in result):
                raise RuntimeError('subscription_rejected')
            self._state = 'listening'
            window, count = self._clock(), 0
            async for message in client.messages:
                now = self._clock()
                if now - window >= 1:
                    window, count = now, 0
                count += 1
                if count > MAX_RATE:
                    self._dropped += 1
                    continue
                topic, payload = str(message.topic), message.payload
                if (not isinstance(payload, bytes) or len(payload) > MAX_PAYLOAD or
                        len(topic.encode('utf-8')) > MAX_FILTER or not topic or
                        any(ord(c) < 32 or ord(c) == 127 for c in topic)):
                    self._dropped += 1
                    continue
                if topic not in self._topics and len(self._topics) >= MAX_TOPICS:
                    self._dropped += 1
                    continue
                self._topics[topic] = {'topic': topic, **detect_payload(payload),
                    'received_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                    'retained': bool(message.retain)}
        self._state = 'disconnected'

    async def _run(self, broker, topic_filter):
        try:
            await asyncio.wait_for(self._inspect(broker, topic_filter), timeout=self._duration)
        except asyncio.TimeoutError:
            self._state = 'expired'
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._state = 'error'
            self._error = str(error) if isinstance(error, RuntimeError) and str(error) in {
                'missing_dependency', 'missing_credential', 'subscription_rejected'} else 'connection_failed'
        finally:
            # Samples exist only while the connection is active.
            self._topics.clear()
