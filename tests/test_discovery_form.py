import pytest
from werkzeug.datastructures import MultiDict
from robot.web.discovery_form import mapping_from_form


def test_null_mapping_requires_real_fields_and_preserves_identity():
    candidate = {'candidate_id': 'a' * 32, 'mapping': None, 'edit': None}
    with pytest.raises(ValueError):
        mapping_from_form(MultiDict(), candidate)
    form = MultiDict({'topic': 'room/temp', 'quantity': 'temperature_c', 'format': 'scalar',
                      'unit': 'c', 'stale_after_seconds': '60'})
    mapping = mapping_from_form(form, candidate)
    assert mapping == {'id': 'discovery-' + 'a' * 32, 'topic': 'room/temp',
                       'quantity': 'temperature_c', 'format': 'scalar', 'unit': 'c', 'stale_after_seconds': 60}


def test_existing_mapping_preserves_unexposed_metadata():
    candidate = {'candidate_id': 'b' * 32, 'mapping': {'zone': 'kitchen'}, 'edit': None}
    form = MultiDict({'topic': 'room/state', 'quantity': 'contact', 'format': 'mapped',
                      'stale_after_seconds': '60', 'payload_one': 'ON', 'payload_two': 'OFF',
                      'state_one': 'open', 'state_two': 'closed'})
    mapping = mapping_from_form(form, candidate)
    assert mapping['zone'] == 'kitchen' and mapping['value_map'] == {'ON': 'open', 'OFF': 'closed'}


def test_binary_edit_preserves_additional_preexisting_states():
    candidate = {'candidate_id': 'b' * 32, 'mapping': {'value_map': {'ON': 'open', 'OFF': 'closed', 'UNKNOWN': 'unknown'}}, 'edit': None}
    form = MultiDict({'topic': 'room/state', 'quantity': 'contact', 'format': 'mapped',
                      'stale_after_seconds': '60', 'payload_one': 'ON', 'payload_two': 'OFF',
                      'state_one': 'open', 'state_two': 'closed'})
    assert mapping_from_form(form, candidate)['value_map']['UNKNOWN'] == 'unknown'
