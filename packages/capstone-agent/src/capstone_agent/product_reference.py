"""Closed product-reference wire contract shared with isolated parsers.

No HTTP, thread service, storage or authority dependencies. A valid reference
identifies a resource and does not confer permission to read it.
"""
import re


ORIGINS = {'native_file', 'task_delivery', 'domain_result', 'process_record'}
REF_FIELDS = {'schema', 'thread_id', 'product_id', 'origin', 'scope', 'event_seq',
              'revision', 'digest', 'work_id', 'attempt_id', 'producer_attempt_id'}


def checked_ref(value):
    if (not isinstance(value, dict) or set(value) != REF_FIELDS
            or value['schema'] != 'capstone-product-ref/1' or not isinstance(value['origin'], str)
            or value['origin'] not in ORIGINS
            or not isinstance(value['scope'], str) or value['scope'] not in {'instruction', 'task'}
            or type(value['event_seq']) is not int or not 0 < value['event_seq'] < 2**63
            or not isinstance(value['digest'], str) or not re.fullmatch('[a-f0-9]{64}', value['digest'])
            or (value['revision'] is not None and (type(value['revision']) is not int or value['revision'] < 1))):
        raise ValueError('invalid product reference')
    for key in ('thread_id', 'product_id', 'work_id', 'attempt_id', 'producer_attempt_id'):
        item = value[key]
        if item is None and key not in {'thread_id', 'product_id'}:
            continue
        if not isinstance(item, str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}', item):
            raise ValueError('invalid product identity')
    # All fields are scalar. Preserve the existing canonical key order.
    return dict(sorted(value.items()))
