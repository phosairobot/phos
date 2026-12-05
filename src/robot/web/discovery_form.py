"""Convert discovery review controls into the existing source mapping schema."""
from copy import deepcopy


def mapping_from_form(form, candidate):
    base = candidate.get('edit') or {}
    mapping = deepcopy(base.get('mapping') or candidate.get('mapping') or {})
    mapping['id'] = 'discovery-' + candidate['candidate_id']
    for key in ('topic', 'quantity', 'format'):
        mapping[key] = form.get(key, '').strip()
    for key in ('device_id', 'entity_id', 'field', 'availability_topic', 'available_payload', 'unavailable_payload'):
        value = form.get(key, '').strip()
        if value:
            mapping[key] = value
        else:
            mapping.pop(key, None)
    if mapping['format'] != 'json':
        mapping.pop('field', None)
    mapping['unit'] = form.get('unit', '').strip() or None
    mapping['stale_after_seconds'] = float(form.get('stale_after_seconds', ''))
    interval = form.get('expected_interval_seconds', '').strip()
    if interval:
        mapping['expected_interval_seconds'] = float(interval)
    else:
        mapping.pop('expected_interval_seconds', None)
    if mapping['quantity'] in {'presence', 'occupancy', 'motion', 'contact', 'proximity'}:
        one, two = form.get('payload_one', ''), form.get('payload_two', '')
        if not one or not two or one == two:
            raise ValueError('Invalid binary payload mapping')
        extra = dict(mapping.get('value_map') or {})
        old = list(extra)[:2]
        for key in old:
            extra.pop(key)
        extra.update({one: form.get('state_one', ''), two: form.get('state_two', '')})
        mapping['value_map'] = extra
    else:
        mapping.pop('value_map', None)
    return mapping
