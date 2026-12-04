"""Project directory facts from structured gateway results for the exploration map."""

import hashlib
import json
import math


_RESERVED = frozenset({'object_ref', 'name', 'object_type_label', 'relations', 'metrics', 'source_evidence', 'attributes', 'properties', 'id', 'kind', 'identity', 'source_receipt', 'measurement_id', 'measurement_object_type', 'unit'})


def _text(value, limit=256):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if 0 < len(value) <= limit and all(ord(c) >= 32 and not 127 <= ord(c) <= 159 for c in value) else None


def _scalar_attributes(*sources):
    result = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if len(result) >= 12:
                return result
            key = _text(key, 64)
            if not key or key in _RESERVED or key in result:
                continue
            if type(value) is bool or type(value) is int or (type(value) is float and math.isfinite(value)):
                result[key] = value
            elif isinstance(value, str) and _text(value, 160):
                result[key] = _text(value, 160)
    return result or None


def _merge_document(existing, incoming):
    merged = {**existing, **incoming}
    for field in ('type_label', 'unit', 'description', 'source_table'):
        if not incoming.get(field) and existing.get(field):
            merged[field] = existing[field]
    old = existing.get('attributes') if isinstance(existing.get('attributes'), dict) else {}
    new = incoming.get('attributes') if isinstance(incoming.get('attributes'), dict) else {}
    if old or new:
        merged['attributes'] = dict(list({**old, **new}.items())[:12])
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
        incoming = {'id': key, 'kind': kind, 'label': label, 'identity': list(identity),
                    **{k: v for k, v in metadata.items() if _text(v) or (k == 'attributes' and isinstance(v, dict) and v)}}
        nodes[key] = _merge_document(nodes[key], incoming) if key in nodes else incoming
        return key

    def obj(row):
        if not isinstance(row, dict) or not isinstance(row.get('object_ref'), dict):
            return None
        ref = row['object_ref']
        return node('object', [ref.get(k) for k in ('source_instance', 'object_type', 'object_id')],
                    row.get('name'), type_label=row.get('object_type_label'),
                    attributes=_scalar_attributes(row.get('attributes'), row.get('properties'), row))

    def edge(start, end, relation, **metadata):
        key = _identifier([start, end, relation])
        edges[key] = {'id': key, 'source': start, 'target': end, 'relation': relation,
                      **{k: v for k, v in metadata.items() if _text(v)}}

    def rows(key):
        value = data.get(key)
        return value if isinstance(value, list) else ()

    for item in rows('objects'):
        obj(item)
    origin = obj(data.get('object'))
    if origin:
        instance = nodes[origin]['identity'][0]
        for rel in rows('relations'):
            if not isinstance(rel, dict) or rel.get('status') != 'resolved' or not _text(rel.get('relation')):
                continue
            targets = rel.get('targets')
            if not isinstance(targets, list) or len(targets) != 1:
                continue
            target = obj(targets[0])
            evidence = rel.get('source_evidence')
            if target and nodes[target]['identity'][0] == instance and isinstance(evidence, dict):
                edge(origin, target, rel['relation'], field=evidence.get('field'), table=evidence.get('table'))
        for metric in rows('metrics'):
            if not isinstance(metric, dict):
                continue
            evidence = metric.get('source_evidence')
            key = evidence.get('key') if isinstance(evidence, dict) else None
            metric_type = metric.get('measurement_object_type')
            if isinstance(key, dict) and key.get('MEAS_ID') == metric.get('measurement_id'):
                if metric_type and metric_type != key.get('OBJ_ID'):
                    continue
                metric_type = key.get('OBJ_ID')
            target = node('metric', [instance, metric_type, metric.get('measurement_id')],
                          metric.get('name'), unit=metric.get('unit'),
                          attributes=_scalar_attributes(metric.get('attributes'), metric.get('properties'), metric))
            if target:
                edge(origin, target, 'catalog_metric')
    instance = _text(data.get('source_instance')) or (nodes[origin]['identity'][0] if origin else None) or 'catalog'
    catalog = {}
    for entry in rows('object_types'):
        if not isinstance(entry, dict):
            continue
        otype = _text(entry.get('object_type') or entry.get('type') or entry.get('id'))
        if not otype:
            continue
        key = node('object_type', [instance, otype], _text(entry.get('label') or entry.get('name') or otype),
                   description=entry.get('description'), source_table=entry.get('source_table') or entry.get('table'))
        if key:
            catalog[otype] = (key, entry)
    for key, entry in catalog.values():
        relations = entry.get('relations')
        if not isinstance(relations, list):
            continue
        for rel in relations:
            if not isinstance(rel, dict) or not _text(rel.get('relation')):
                continue
            targets = rel.get('target_object_types')
            if not isinstance(targets, list):
                continue
            for target in targets:
                if isinstance(target, str) and target in catalog:
                    edge(key, catalog[target][0], rel['relation'], kind='type_relation', field=rel.get('source_field') or rel.get('field'))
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

    def observe(self, workspace, binding, content, receipt):
        from contextlib import closing
        facts = directory_facts(content)
        if not facts:
            return
        scope = (workspace, binding['connection_id'], binding['instance_id'])
        provenance = {key: receipt[key] for key in ('tool', 'tool_call_id', 'observed_at', 'output_sha256')}
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for category, items in facts.items():
                for item in items:
                    incoming = {**item, 'source_receipt': provenance}
                    existing = db.execute("""SELECT document, observed_at FROM map_item
                        WHERE workspace=? AND connection=? AND instance=? AND category=? AND identity=?""",
                        (*scope, category, item['id'])).fetchone()
                    if existing and receipt['observed_at'] <= existing[1]:
                        continue
                    if existing:
                        incoming = _merge_document(json.loads(existing[0]), incoming)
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
            result[category].append(json.loads(document))
        return result
