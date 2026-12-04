"""Project directory facts from structured gateway results for the exploration map."""

import hashlib
import json
import math


MAX_CANDIDATE_LIST_OBSERVE = 25
MAX_SOURCE_RECEIPTS = 20

_RESERVED = frozenset({
    'object_ref', 'name', 'object_type_label', 'relations', 'metrics', 'source_evidence',
    'attributes', 'properties', 'id', 'kind', 'identity', 'source_receipt', 'source_receipts',
    'measurement_id', 'measurement_object_type', 'measurement_object_type_label', 'unit',
    'detail_tool', 'find_tool', 'exploration', 'queryable', 'reason',
    'direct_relations', 'direct_relation_types', 'relationship_edges',
    'source_table', 'table', 'description', 'summary', 'label',
    'object_type', 'type', 'matched_by', 'candidate',
    'definition', 'obsolete', 'query_options', 'queryability', 'window_data_verified',
    'gaps', 'database_series', 'table_pattern', 'object_table', 'sample_seconds',
    'bucket_seconds', 'value_columns', 'value_column', 'object_column',
    'measurement_column', 'source_column', 'time_column', 'timezone',
    'OBJ_ID', 'MEAS_ID', 'NAME_CHN', 'TABLE_NAME_ENG', 'TABLE_NAME_CHN', 'DESCR', 'UNIT',
})


def _text(value, limit=256):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if 0 < len(value) <= limit and all(ord(c) >= 32 and not 127 <= ord(c) <= 159 for c in value) else None


def _is_excluded_attr_key(key):
    return key in _RESERVED or key.endswith('_tool') or key.endswith('_ref')


def _scalar_attributes(*sources):
    result = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if len(result) >= 12:
                return result
            key = _text(key, 64)
            if not key or _is_excluded_attr_key(key) or key in result:
                continue
            if type(value) is bool or type(value) is int or (type(value) is float and math.isfinite(value)):
                result[key] = value
            elif isinstance(value, str):
                cleaned = _text(value, 160)
                if cleaned is not None:
                    result[key] = cleaned
    return result or None


def _clean_stored_attributes(attrs):
    if not isinstance(attrs, dict):
        return {}
    return {
        k: v for k, v in attrs.items()
        if isinstance(k, str) and not _is_excluded_attr_key(k)
    }


def _clean_receipt(raw):
    if not isinstance(raw, dict):
        return None
    cleaned = {}
    for key in ('tool', 'tool_call_id', 'observed_at', 'output_sha256', 'thread_id', 'attempt_id'):
        val = _text(raw.get(key), 256)
        if val:
            cleaned[key] = val
    return cleaned if cleaned else None


def _receipt_identity(receipt):
    tool = receipt.get('tool') or ''
    call_id = receipt.get('tool_call_id') or ''
    if call_id:
        return (tool, call_id)
    return (tool, '', receipt.get('observed_at') or '', receipt.get('output_sha256') or '')


def _merge_receipts(existing_doc, incoming_receipt):
    by_key = {}
    candidates = []
    if isinstance(existing_doc, dict):
        raw_list = existing_doc.get('source_receipts')
        if isinstance(raw_list, list):
            candidates.extend(raw_list)
        if isinstance(existing_doc.get('source_receipt'), dict):
            candidates.append(existing_doc['source_receipt'])
    if isinstance(incoming_receipt, dict):
        candidates.append(incoming_receipt)

    for raw in candidates:
        cleaned = _clean_receipt(raw)
        if not cleaned:
            continue
        key = _receipt_identity(cleaned)
        prior = by_key.get(key)
        if prior is None:
            by_key[key] = cleaned
            continue
        # Preserve non-empty attribution fields while letting the newer timestamp win
        if (cleaned.get('observed_at') or '') >= (prior.get('observed_at') or ''):
            by_key[key] = {**prior, **cleaned}
        else:
            by_key[key] = {**cleaned, **prior}

    ordered = sorted(
        by_key.values(),
        key=lambda r: (r.get('observed_at') or '', r.get('tool_call_id') or '', r.get('tool') or ''),
        reverse=True,
    )
    return ordered[:MAX_SOURCE_RECEIPTS]


def _merge_document(existing, incoming):
    merged = {**existing, **incoming}
    for field in ('type_label', 'unit', 'description', 'source_table'):
        if not incoming.get(field) and existing.get(field):
            merged[field] = existing[field]
    old = _clean_stored_attributes(existing.get('attributes'))
    new = _clean_stored_attributes(incoming.get('attributes'))
    combined = {**old, **new}
    if combined:
        merged['attributes'] = dict(list(combined.items())[:12])
    else:
        merged.pop('attributes', None)
    if existing.get('candidate') is True and incoming.get('candidate') is True:
        merged['candidate'] = True
    else:
        merged.pop('candidate', None)
    return merged


def _identifier(parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def directory_facts(content):
    """Return source-local identities. The caller owns gateway and access scoping."""
    if not isinstance(content, dict) or content.get('status') not in ('ok', 'partial'):
        return None
    data = content.get('data')
    if not isinstance(data, dict):
        return None
    nodes, edges = {}, {}

    def node(kind, identity, label, **metadata):
        if not all(_text(part) for part in (*identity, label)):
            return None
        key = _identifier([kind, *identity])
        extra = {}
        for k, v in metadata.items():
            if k == 'attributes' and isinstance(v, dict) and v:
                extra[k] = v
            elif k == 'candidate':
                if v is True:
                    extra[k] = True
            elif _text(v):
                extra[k] = _text(v)
        incoming = {'id': key, 'kind': kind, 'label': _text(label), 'identity': [_text(p) for p in identity], **extra}
        nodes[key] = _merge_document(nodes[key], incoming) if key in nodes else incoming
        return key

    def obj(row, *, candidate=False):
        if not isinstance(row, dict) or not isinstance(row.get('object_ref'), dict):
            return None
        ref = row['object_ref']
        return node('object', [ref.get(k) for k in ('source_instance', 'object_type', 'object_id')],
                    row.get('name'), type_label=row.get('object_type_label'),
                    attributes=_scalar_attributes(row.get('attributes'), row.get('properties'), row),
                    candidate=candidate)

    def edge(start, end, relation, **metadata):
        key = _identifier([start, end, relation])
        edges[key] = {'id': key, 'source': start, 'target': end, 'relation': relation,
                      **{k: _text(v) for k, v in metadata.items() if _text(v)}}

    def rows(key):
        value = data.get(key)
        return value if isinstance(value, list) else ()

    object_rows = rows('objects')
    has_origin = isinstance(data.get('object'), dict)
    raw_offset = data.get('offset')
    has_offset = type(raw_offset) is int and raw_offset > 0
    if has_origin or (len(object_rows) <= MAX_CANDIDATE_LIST_OBSERVE and not has_offset):
        for item in object_rows:
            obj(item, candidate=True)

    confirmed_ids = set()
    origin = obj(data.get('object'), candidate=False)
    if origin:
        confirmed_ids.add(origin)
        instance = nodes[origin]['identity'][0]
        for rel in rows('relations'):
            if not isinstance(rel, dict) or rel.get('status') != 'resolved' or not _text(rel.get('relation')):
                continue
            targets = rel.get('targets')
            if not isinstance(targets, list) or len(targets) != 1:
                continue
            target = obj(targets[0], candidate=False)
            evidence = rel.get('source_evidence')
            if target:
                confirmed_ids.add(target)
                if nodes[target]['identity'][0] == instance and isinstance(evidence, dict):
                    edge(origin, target, rel['relation'], field=evidence.get('field'), table=evidence.get('table'))
    for confirmed_key in confirmed_ids:
        nodes[confirmed_key].pop('candidate', None)

    default_instance = _text(data.get('source_instance')) or (nodes[origin]['identity'][0] if origin else None) or 'catalog'

    for metric in rows('metrics'):
        if not isinstance(metric, dict) or metric.get('obsolete') is True:
            continue
        evidence = metric.get('source_evidence')
        key = evidence.get('key') if isinstance(evidence, dict) else None
        q_metric_ref = None
        q_opts = metric.get('query_options')
        if isinstance(q_opts, list):
            for opt in q_opts:
                if isinstance(opt, dict) and isinstance(opt.get('metric_ref'), dict):
                    q_metric_ref = opt['metric_ref']
                    break
        metric_type = metric.get('measurement_object_type')
        if isinstance(key, dict) and key.get('MEAS_ID') == metric.get('measurement_id'):
            if metric_type and metric_type != key.get('OBJ_ID'):
                continue
            metric_type = key.get('OBJ_ID')
        if not metric_type and isinstance(q_metric_ref, dict):
            metric_type = q_metric_ref.get('measurement_object_type')
        q_obj_ref = q_metric_ref.get('object_ref') if isinstance(q_metric_ref, dict) else None
        m_instance = (
            (nodes[origin]['identity'][0] if origin else None)
            or (q_obj_ref.get('source_instance') if isinstance(q_obj_ref, dict) else None)
            or default_instance
        )
        metric_type_label = (
            _text(metric.get('measurement_object_type_label'))
            or (nodes[origin].get('type_label') if origin else None)
        )
        m_desc = metric.get('definition') or metric.get('description')
        m_table = evidence.get('table') if isinstance(evidence, dict) else None
        target = node('metric', [m_instance, metric_type, metric.get('measurement_id')],
                      metric.get('name'), unit=metric.get('unit'), type_label=metric_type_label,
                      description=m_desc, source_table=m_table,
                      attributes=_scalar_attributes(metric.get('attributes'), metric.get('properties'), metric))
        if origin and target and nodes[origin]['identity'][0] == m_instance:
            edge(origin, target, 'catalog_metric')

    for series in rows('database_series'):
        if not isinstance(series, dict):
            continue
        mtype = _text(series.get('object_type'))
        if not mtype:
            continue
        node('metric_type', [default_instance, mtype], _text(series.get('label')) or mtype,
             source_table=series.get('object_table'), description=series.get('table_pattern'))

    for key_name in ('rows', 'records'):
        rec_rows = rows(key_name)
        if not rec_rows or len(rec_rows) > 200 or has_offset:
            continue
        for item in rec_rows:
            if not isinstance(item, dict):
                continue
            obj_id = _text(item.get('OBJ_ID'))
            meas_id = _text(item.get('MEAS_ID'))
            name_chn = _text(item.get('NAME_CHN'))
            if obj_id and meas_id and name_chn:
                node('metric', [default_instance, obj_id, meas_id], name_chn,
                     unit=item.get('UNIT'), description=item.get('DESCR'),
                     type_label=item.get('TABLE_NAME_CHN'), source_table=item.get('TABLE_NAME_ENG'))

    instance = default_instance
    catalog = {}
    for entry in rows('object_types'):
        if not isinstance(entry, dict):
            continue
        otype = _text(entry.get('object_type') or entry.get('type') or entry.get('id'))
        if not otype:
            continue
        exploration = entry.get('exploration')
        exploration_table = exploration.get('table') if isinstance(exploration, dict) else None
        source_table = entry.get('source_table') or entry.get('table') or exploration_table
        description = entry.get('description') or entry.get('summary')
        key = node('object_type', [instance, otype], _text(entry.get('label') or entry.get('name') or otype),
                   description=description, source_table=source_table)
        if key:
            catalog[otype] = (key, entry)
    for key, entry in catalog.values():
        rel_lists = [
            *(entry['relations'] if isinstance(entry.get('relations'), list) else ()),
            *(entry['direct_relations'] if isinstance(entry.get('direct_relations'), list) else ()),
        ]
        for rel in rel_lists:
            if not isinstance(rel, dict) or not _text(rel.get('relation')):
                continue
            targets = rel.get('target_object_types')
            if not isinstance(targets, list):
                continue
            for target in targets:
                if isinstance(target, str) and target in catalog:
                    edge(key, catalog[target][0], rel['relation'], kind='type_relation',
                         field=rel.get('source_field') or rel.get('field'))
    if nodes:
        return {'nodes': list(nodes.values()), 'edges': list(edges.values())}
    return None


class GatewayMapStore:
    """Idempotent materialized directory, scoped to the workspace and bound gateway."""

    def __init__(self, path):
        self.path = path

    def _connect(self):
        import sqlite3
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("""CREATE TABLE IF NOT EXISTS map_item (
            seq INTEGER PRIMARY KEY, workspace TEXT NOT NULL, connection TEXT NOT NULL,
            instance TEXT NOT NULL, category TEXT NOT NULL, identity TEXT NOT NULL,
            document TEXT NOT NULL, observed_at TEXT NOT NULL,
            UNIQUE(workspace, connection, instance, category, identity))""")
        return db

    def observe(self, workspace, binding, content, receipt, *, thread_id=None, attempt_id=None):
        from contextlib import closing
        facts = directory_facts(content)
        if not facts:
            return
        scope = (workspace, binding['connection_id'], binding['instance_id'])
        provenance = {
            key: receipt[key]
            for key in ('tool', 'tool_call_id', 'observed_at', 'output_sha256')
            if key in receipt
        }
        resolved_thread_id = _text(thread_id or receipt.get('thread_id'), 128)
        resolved_attempt_id = _text(attempt_id or receipt.get('attempt_id') or receipt.get('parent_attempt_id'), 128)
        if resolved_thread_id:
            provenance['thread_id'] = resolved_thread_id
        if resolved_attempt_id:
            provenance['attempt_id'] = resolved_attempt_id

        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for category, items in facts.items():
                for item in items:
                    existing = db.execute("""SELECT document, observed_at FROM map_item
                        WHERE workspace=? AND connection=? AND instance=? AND category=? AND identity=?""",
                        (*scope, category, item['id'])).fetchone()
                    if existing:
                        existing_doc = json.loads(existing[0])
                        merged_receipts = _merge_receipts(existing_doc, provenance)
                        if receipt['observed_at'] <= existing[1]:
                            if existing_doc.get('source_receipts') != merged_receipts:
                                existing_doc['source_receipts'] = merged_receipts
                                db.execute("""UPDATE map_item SET document=?
                                    WHERE workspace=? AND connection=? AND instance=? AND category=? AND identity=?""",
                                    (json.dumps(existing_doc, ensure_ascii=False), *scope, category, item['id']))
                            continue
                        incoming = {**item, 'source_receipt': merged_receipts[0], 'source_receipts': merged_receipts}
                        incoming = _merge_document(existing_doc, incoming)
                        incoming['source_receipt'] = merged_receipts[0]
                        incoming['source_receipts'] = merged_receipts
                    else:
                        receipts = _merge_receipts({}, provenance)
                        incoming = {**item, 'source_receipt': receipts[0], 'source_receipts': receipts}
                    db.execute("""INSERT INTO map_item
                        (workspace,connection,instance,category,identity,document,observed_at)
                        VALUES (?,?,?,?,?,?,?) ON CONFLICT(workspace,connection,instance,category,identity)
                        DO UPDATE SET document=excluded.document, observed_at=excluded.observed_at""",
                        (*scope, category, item['id'], json.dumps(incoming, ensure_ascii=False), receipt['observed_at']))

    def page(self, workspace, binding, after=0, limit=100):
        from contextlib import closing
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid map page')
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT seq, category, document FROM map_item
                WHERE workspace=? AND connection=? AND instance=? AND seq>? ORDER BY seq LIMIT ?""",
                (workspace, binding['connection_id'], binding['instance_id'], after, limit+1)).fetchall()
        result = {'nodes': [], 'edges': [], 'next_after': rows[limit-1][0] if len(rows)>limit else None}
        for _, category, document in rows[:limit]:
            doc = json.loads(document)
            if category == 'nodes' and 'attributes' in doc:
                cleaned = _clean_stored_attributes(doc.get('attributes'))
                if cleaned:
                    doc['attributes'] = cleaned
                else:
                    doc.pop('attributes', None)
            result[category].append(doc)
        return result
