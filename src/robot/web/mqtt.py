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
        document['physical_context']['source_locations'] = [item for item in document['physical_context']['source_locations']
            if item['provider_id'] != original]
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


def prepare_source(service, form):
    """Validate one manual source edit and its canonical location in one YAML candidate."""
    import uuid
    document = service.read()
    if form.get('revision') != service.revision(document):
        raise ConfigurationError('Configuration changed. Reload before saving.')
    allowed = {'csrf_token', 'revision', 'action', 'provider_id', 'source_id', 'name', 'topic',
               'device_id', 'quantity', 'format', 'field', 'unit', 'stale_after_seconds',
               'expected_interval_seconds', 'availability_topic', 'available_payload',
               'unavailable_payload', 'timestamp_field', 'clock_domain', 'upstream_id_field',
               'payload_one', 'state_one', 'payload_two', 'state_two', 'location_id'}
    if set(form) - allowed:
        raise ConfigurationError('Unexpected MQTT source fields.')
    provider_id = form.get('provider_id', '')
    broker = next((item for item in document['mqtt']['brokers'] if item['id'] == provider_id), None)
    if broker is None:
        raise ConfigurationError('MQTT broker no longer exists. Reload before saving.')
    source_id = form.get('source_id', '')
    source = next((item for item in broker['sources'] if item['id'] == source_id), None) if source_id else None
    if source_id and source is None:
        raise ConfigurationError('MQTT source no longer exists. Reload before saving.')
    action = form.get('action')
    if action == 'source_remove':
        if source is None:
            raise ConfigurationError('Select a configured MQTT source to remove.')
        broker['sources'].remove(source)
        document['physical_context']['source_locations'] = [item for item in document['physical_context']['source_locations']
            if (item['provider_id'], item['source_key']) != (provider_id, source_id)]
        assignment = None
    elif action == 'source_save':
        if 'location_id' not in form:
            raise ConfigurationError('Choose a Location or Unassigned for the MQTT source.')
        if source is None and not form.get('name', '').strip():
            raise ConfigurationError('Enter a readable MQTT sensor name.')
        mapping = deepcopy(source) if source else {'id': 'manual-' + uuid.uuid4().hex[:16]}
        for key in ('topic', 'quantity', 'format'):
            mapping[key] = form.get(key, '').strip()
        for key, field in (('entity_id', 'name'), ('device_id', 'device_id'), ('field', 'field'),
                           ('availability_topic', 'availability_topic'), ('available_payload', 'available_payload'),
                           ('unavailable_payload', 'unavailable_payload'), ('timestamp_field', 'timestamp_field'),
                           ('clock_domain', 'clock_domain'), ('upstream_id_field', 'upstream_id_field')):
            value = form.get(field, '').strip()
            if value:
                mapping[key] = value
            else:
                mapping.pop(key, None)
        if mapping['format'] != 'json':
            for key in ('field', 'timestamp_field', 'clock_domain', 'upstream_id_field'):
                mapping.pop(key, None)
        mapping['unit'] = form.get('unit', '').strip() or None
        try:
            mapping['stale_after_seconds'] = float(form.get('stale_after_seconds', ''))
            interval = form.get('expected_interval_seconds', '').strip()
            if interval:
                mapping['expected_interval_seconds'] = float(interval)
            else:
                mapping.pop('expected_interval_seconds', None)
        except ValueError:
            raise ConfigurationError('Enter valid MQTT source timing values.') from None
        if mapping['quantity'] in {'presence', 'occupancy', 'motion', 'contact', 'proximity'}:
            values = dict(mapping.get('value_map') or {})
            for key in list(values)[:2]:
                values.pop(key)
            one, two = form.get('payload_one', '').strip(), form.get('payload_two', '').strip()
            if not one or not two or one == two:
                raise ConfigurationError('Enter two distinct MQTT payload values.')
            values.update({one: form.get('state_one', ''), two: form.get('state_two', '')})
            mapping['value_map'] = values
        else:
            mapping.pop('value_map', None)
        if source is None:
            broker['sources'].append(mapping)
        else:
            broker['sources'][broker['sources'].index(source)] = mapping
        location_id = form.get('location_id', '')
        if location_id and location_id not in {item['id'] for item in document['physical_context']['locations']}:
            raise ConfigurationError('Select a configured location or Unassigned.')
        document['physical_context']['source_locations'] = [item for item in document['physical_context']['source_locations']
            if (item['provider_id'], item['source_key']) != (provider_id, mapping['id'])]
        if location_id:
            document['physical_context']['source_locations'].append(
                {'provider_id': provider_id, 'source_key': mapping['id'], 'location_id': location_id})
        assignment = {'provider_id': provider_id, 'assignments': {mapping['id']: location_id}}
    else:
        raise ConfigurationError('Unknown MQTT source operation.')
    candidate = RuntimeConfig.from_dict(document, base_dir=service.path.parent)
    return candidate, assignment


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
