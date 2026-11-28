# SPDX-License-Identifier: Apache-2.0
"""Structured MQTT form conversion; canonical RuntimeConfig owns validation."""
from copy import deepcopy

from robot.config import ConfigurationError, RuntimeConfig

# Initial values for a new form, never an independent runtime configuration.
def new_broker():
    return dict(id='', host='', port=1883, client_id='', username_ref=None,
                password_ref=None, protocol='3.1.1', tls=dict(enabled=False, ca_file=None),
                keepalive=60, timeout_seconds=10, qos=1, retry_initial_seconds=1,
                retry_max_seconds=60, sources=[],
                discovery=dict(enabled=True, prefix='homeassistant'))


NUMBERS = {'port': (int, 1, 65535), 'keepalive': (int, 1, 3600),
           'qos': (int, 0, 2), 'timeout_seconds': (float, .1, 3600),
           'retry_initial_seconds': (float, .1, 3600),
           'retry_max_seconds': (float, .1, 3600),
           'max_clock_skew_seconds': (float, 0, 86400)}
TEXT = ('id', 'host', 'client_id', 'username_ref', 'password_ref', 'protocol')


def prepare(service, form):
    document = service.read()
    if form.get('revision') != service.revision(document):
        raise ConfigurationError('Configuration changed. Reload before saving.')
    allowed = {'csrf_token', 'revision', 'action', 'original_id', 'enabled',
               'tls_enabled', 'ca_file', 'discovery_enabled', 'discovery_prefix',
               'trusted_clock_domains', 'username', 'password', *TEXT, *NUMBERS}
    if set(form) - allowed:
        raise ConfigurationError('Unexpected MQTT form fields.')
    action = form.get('action')
    brokers = document['mqtt']['brokers']
    original = form.get('original_id', '')
    existing = next((b for b in brokers if b['id'] == original), None)
    if action == 'toggle':
        document['mqtt']['enabled'] = form.get('enabled') == 'on'
    elif action == 'retry':
        pass
    elif action == 'remove':
        if existing is None:
            raise ConfigurationError('Broker no longer exists. Reload before saving.')
        brokers.remove(existing)
    elif action == 'save':
        if original and existing is None:
            raise ConfigurationError('Broker no longer exists. Reload before saving.')
        broker = deepcopy(existing) if existing else new_broker()
        for key in TEXT:
            broker[key] = form.get(key, '').strip() or None
        for key, (convert, minimum, maximum) in NUMBERS.items():
            if key not in form and key == 'max_clock_skew_seconds':
                continue
            try:
                value = convert(form.get(key, ''))
                if not minimum <= value <= maximum:
                    raise ValueError
            except (ValueError, TypeError):
                raise ConfigurationError(f'mqtt.brokers.{key}: enter {"an integer" if convert is int else "a number"} from {minimum} to {maximum}.') from None
            broker[key] = value
        if any(b is not existing and b['id'] == broker['id'] for b in brokers):
            raise ConfigurationError('mqtt.brokers.id: choose a unique broker identifier.')
        broker['tls'] = dict(enabled=form.get('tls_enabled') == 'on', ca_file=form.get('ca_file', '').strip() or None)
        broker['discovery'] = dict(enabled=form.get('discovery_enabled') == 'on', prefix=form.get('discovery_prefix', '').strip())
        if 'trusted_clock_domains' in form:
            broker['trusted_clock_domains'] = [x.strip() for x in form['trusted_clock_domains'].split(',') if x.strip()]
        # Generate opaque, valid logical references only for explicitly supplied
        # credentials. Existing references and blank password inputs are preserved.
        import uuid
        writes = []
        for key in ('username', 'password'):
            value = form.get(key, '')
            if value:
                ref = 'mqtt.credential_' + uuid.uuid4().hex + '.' + key
                broker[key + '_ref'] = ref
                writes.append((ref, value))
        if existing is not None:
            brokers[brokers.index(existing)] = broker
        else:
            brokers.append(broker)
    else:
        raise ConfigurationError('Unknown MQTT operation.')
    from robot.mqtt_config import preserve_mqtt_authorization
    document['mqtt'] = preserve_mqtt_authorization(service.read()['mqtt'], document['mqtt'])
    candidate = RuntimeConfig.from_dict(document, base_dir=service.path.parent)
    return candidate, writes if action == 'save' else []


def broker_view(broker, form):
    """Keep non-secret edits visible after validation; never reflect credentials."""
    if not form or form.get('action') != 'save' or form.get('original_id', '') != broker['id']:
        return broker
    view = deepcopy(broker)
    for key in (*TEXT, *NUMBERS):
        if key in form:
            view[key] = form[key]
    view['tls'] = dict(enabled=form.get('tls_enabled') == 'on', ca_file=form.get('ca_file', ''))
    view['discovery'] = dict(enabled=form.get('discovery_enabled') == 'on', prefix=form.get('discovery_prefix', ''))
    view['trusted_clock_domains'] = form.get('trusted_clock_domains', '').split(',')
    return view
