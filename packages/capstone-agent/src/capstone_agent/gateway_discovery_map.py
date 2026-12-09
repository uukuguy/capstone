"""Project directory facts from structured gateway results for the exploration map."""

import hashlib
import json
import math
from datetime import datetime, timezone

DIRECTORY_FACTS_SCHEMA = 'gateway-directory-facts/1'
DIRECTORY_FACTS_RESOURCE = 'gateway://directory-facts/v1'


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


def _scalar_id_text(value, limit=256):
    if type(value) is int:
        return str(value)
    return _text(value, limit)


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
    existing_ident = existing.get('identity')
    if (
        isinstance(existing_ident, list) and len(existing_ident) >= 2
        and _text(existing.get('label')) and existing.get('label') != existing_ident[-1]
        and incoming.get('label') in (existing_ident[-1], incoming.get('source_table'))
    ):
        merged['label'] = existing['label']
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


def _extract_record_attributes(record, pk_col):
    if not isinstance(record, dict):
        return None
    skip_upper = {pk_col.upper(), 'NAME', 'NAME_CHN', 'LABEL'}
    filtered = {
        k: v for k, v in record.items()
        if isinstance(k, str) and k.upper() not in skip_upper
    }
    return _scalar_attributes(filtered)


def _merge_catalog_schema(catalog_schema):
    table_to_type = {}
    relations_by_type_field = {}
    existing_objects = {}
    existing_types = {}
    default_instance = None
    if isinstance(catalog_schema, dict):
        for k, v in (catalog_schema.get('table_to_type') or {}).items():
            if isinstance(k, str) and isinstance(v, dict):
                table_to_type[k.upper()] = dict(v)
        for k, v in (catalog_schema.get('relations_by_type_field') or {}).items():
            if isinstance(k, tuple) and len(k) == 2 and isinstance(v, list):
                relations_by_type_field[(k[0], k[1].upper())] = list(v)
        for k, v in (catalog_schema.get('existing_objects') or {}).items():
            if isinstance(k, tuple) and len(k) == 2 and isinstance(v, str):
                existing_objects[k] = v
        for k, v in (catalog_schema.get('existing_types') or {}).items():
            if isinstance(k, str) and isinstance(v, str):
                existing_types[k] = v
        default_instance = _text(catalog_schema.get('default_source_instance'))
    return table_to_type, relations_by_type_field, existing_objects, existing_types, default_instance


def build_catalog_schema(items):
    nodes_by_id = {}
    edge_docs = []
    for cat, doc in items:
        if not isinstance(doc, dict) or not doc.get('id'):
            continue
        if cat == 'nodes':
            nodes_by_id[doc['id']] = doc
        elif cat == 'edges':
            edge_docs.append(doc)

    table_to_type = {}
    existing_objects = {}
    existing_types = {}
    instance_counts = {}
    metric_table_fallbacks = []
    for nid, doc in nodes_by_id.items():
        kind = doc.get('kind')
        ident = doc.get('identity')
        if kind == 'object_type' and isinstance(ident, list) and len(ident) >= 2:
            otype = _text(ident[1])
            if otype:
                existing_types[otype] = nid
            src_table = _text(doc.get('source_table'))
            if otype and src_table:
                info = {
                    'object_type': otype,
                    'type_label': _text(doc.get('label')) or otype,
                    'source_table': src_table,
                }
                table_to_type[src_table.upper()] = info
                short_table = src_table.split('.')[-1].upper()
                table_to_type.setdefault(short_table, info)
        elif kind == 'metric' and isinstance(ident, list) and len(ident) >= 2:
            otype = _text(ident[1])
            src_table = _text(doc.get('source_table'))
            if otype and src_table and otype not in {'table', 'metric', 'catalog'}:
                metric_table_fallbacks.append((
                    src_table,
                    {
                        'object_type': otype,
                        'type_label': _text(doc.get('type_label')) or otype,
                        'source_table': src_table,
                    },
                ))
        elif kind == 'object' and isinstance(ident, list) and len(ident) >= 3:
            inst = _text(ident[0])
            otype = _text(ident[1])
            oid = _text(ident[2])
            if inst and otype and oid:
                existing_objects[(otype, oid)] = nid
                instance_counts[inst] = instance_counts.get(inst, 0) + 1
    for src_table, info in metric_table_fallbacks:
        table_to_type.setdefault(src_table.upper(), info)
        table_to_type.setdefault(src_table.split('.')[-1].upper(), info)

    relations_by_type_field = {}
    for edoc in edge_docs:
        if edoc.get('kind') != 'type_relation':
            continue
        src_doc = nodes_by_id.get(edoc.get('source'))
        tgt_doc = nodes_by_id.get(edoc.get('target'))
        field = _text(edoc.get('field'))
        relation = _text(edoc.get('relation'))
        if not (src_doc and tgt_doc and field and relation):
            continue
        s_ident = src_doc.get('identity')
        t_ident = tgt_doc.get('identity')
        if not (isinstance(s_ident, list) and len(s_ident) >= 2 and isinstance(t_ident, list) and len(t_ident) >= 2):
            continue
        src_type = _text(s_ident[1])
        tgt_type = _text(t_ident[1])
        if src_type and tgt_type:
            relations_by_type_field.setdefault((src_type, field.upper()), []).append({
                'target_type': tgt_type,
                'relation': relation,
                'field': field,
            })

    default_instance = None
    if instance_counts:
        default_instance = max(instance_counts.items(), key=lambda item: item[1])[0]
    return {
        'table_to_type': table_to_type,
        'relations_by_type_field': relations_by_type_field,
        'existing_objects': existing_objects,
        'existing_types': existing_types,
        'default_source_instance': default_instance,
    }


def _load_catalog_schema(db, scope):
    rows = db.execute(
        'SELECT category, document FROM map_item WHERE workspace=? AND connection=? AND instance=?',
        scope,
    ).fetchall()
    parsed = []
    for cat, doc_s in rows:
        try:
            doc = json.loads(doc_s)
        except ValueError:
            continue
        parsed.append((cat, doc))
    return build_catalog_schema(parsed)


def directory_facts(content, *, catalog_schema=None):
    """Return source-local identities. The caller owns gateway and access scoping."""
    if not isinstance(content, dict) or content.get('status') not in ('ok', 'partial'):
        return None
    data = content.get('data')
    if not isinstance(data, dict):
        return None
    nodes, edges = {}, {}
    table_to_type, relations_by_type_field, existing_objects, existing_types, schema_default_instance = _merge_catalog_schema(
        catalog_schema
    )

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
        single_exact = (
            not has_origin
            and len(object_rows) == 1
            and not has_offset
            and data.get('next_offset') is None
            and data.get('name_match') == 'exact'
        )
        for item in object_rows:
            obj(item, candidate=not single_exact)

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

    raw_prov = content.get('provenance')
    prov = raw_prov if isinstance(raw_prov, dict) else {}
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

    contract_facts = prov.get('directory_facts')
    has_directory_facts_contract = (
        isinstance(contract_facts, dict) and contract_facts.get('schema') == 'gateway-directory-facts/1'
    )
    if not has_directory_facts_contract:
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

    # Standardized gateway-directory-facts/1 contract emitted in provenance
    if isinstance(contract_facts, dict) and contract_facts.get('schema') == DIRECTORY_FACTS_SCHEMA:
        df_instance = _text(contract_facts.get('source_instance')) or default_instance
        df_catalog = {}
        raw_df_types = contract_facts.get('object_types')
        if isinstance(raw_df_types, list):
            for entry in raw_df_types[:200]:
                if not isinstance(entry, dict):
                    continue
                otype = _scalar_id_text(entry.get('object_type'))
                if not otype:
                    continue
                source_table = _text(entry.get('source_table'))
                label = _text(entry.get('label')) or otype
                key = node('object_type', [df_instance, otype], label,
                           description=entry.get('description'), source_table=source_table)
                if key:
                    df_catalog[otype] = (key, entry)
                    if source_table:
                        info = {'object_type': otype, 'type_label': label, 'source_table': source_table}
                        table_to_type[source_table.upper()] = info
                        table_to_type.setdefault(source_table.split('.')[-1].upper(), info)
            for src_otype, (key, entry) in df_catalog.items():
                raw_rels = entry.get('relations')
                if not isinstance(raw_rels, list):
                    continue
                for rel in raw_rels:
                    if not isinstance(rel, dict) or not _text(rel.get('relation')):
                        continue
                    targets = rel.get('target_object_types')
                    if not isinstance(targets, list):
                        continue
                    rel_field = _text(rel.get('source_field') or rel.get('field'))
                    for target in targets:
                        if not isinstance(target, str):
                            continue
                        tgt_nid = df_catalog[target][0] if target in df_catalog else existing_types.get(target)
                        if tgt_nid:
                            edge(key, tgt_nid, rel['relation'], kind='type_relation', field=rel_field)
                        if rel_field:
                            relations_by_type_field.setdefault((src_otype, rel_field.upper()), []).append({
                                'target_type': target,
                                'relation': _text(rel['relation']),
                                'field': rel_field,
                            })

        raw_df_objs = contract_facts.get('objects')
        if isinstance(raw_df_objs, list) and len(raw_df_objs) <= MAX_CANDIDATE_LIST_OBSERVE:
            emitted_df_objs = {}
            df_rel_candidates = []
            for item in raw_df_objs:
                if not isinstance(item, dict) or not isinstance(item.get('object_ref'), dict):
                    continue
                ref = item['object_ref']
                otype = _scalar_id_text(ref.get('object_type'))
                oid = _scalar_id_text(ref.get('object_id'))
                inst = _text(ref.get('source_instance')) or df_instance
                if not (otype and oid):
                    continue
                nid = node(
                    'object',
                    [inst, otype, oid],
                    item.get('name'),
                    type_label=item.get('object_type_label'),
                    attributes=_scalar_attributes(item.get('attributes'), item.get('properties')),
                    candidate=item.get('candidate') is True,
                )
                if nid:
                    emitted_df_objs[(otype, oid)] = nid
                    if isinstance(item.get('relations'), list):
                        df_rel_candidates.append((nid, item))
            for src_nid, item in df_rel_candidates:
                default_tbl = _text(item.get('source_table'))
                for rel in item['relations']:
                    if not isinstance(rel, dict):
                        continue
                    rel_name = _text(rel.get('relation'))
                    tgt_id = _scalar_id_text(rel.get('target_object_id'))
                    if not (rel_name and tgt_id):
                        continue
                    targets = rel.get('target_object_types')
                    if not isinstance(targets, list):
                        single_tgt = _scalar_id_text(rel.get('target_object_type'))
                        targets = [single_tgt] if single_tgt else []
                    rel_field = _text(rel.get('field'))
                    rel_table = _text(rel.get('table')) or default_tbl
                    for tgt_type in targets:
                        if not isinstance(tgt_type, str) or not tgt_type:
                            continue
                        tgt_nid = (
                            emitted_df_objs.get((tgt_type, tgt_id))
                            or existing_objects.get((tgt_type, tgt_id))
                        )
                        if tgt_nid and tgt_nid != src_nid:
                            edge(src_nid, tgt_nid, rel_name, field=rel_field, table=rel_table)
                            break

        raw_df_metrics = contract_facts.get('metrics')
        if isinstance(raw_df_metrics, list):
            for metric in raw_df_metrics[:200]:
                if not isinstance(metric, dict) or metric.get('obsolete') is True:
                    continue
                mtype = _scalar_id_text(metric.get('measurement_object_type'))
                mid = _scalar_id_text(metric.get('measurement_id'))
                if not (mtype and mid):
                    continue
                node(
                    'metric',
                    [df_instance, mtype, mid],
                    metric.get('name'),
                    unit=metric.get('unit'),
                    type_label=metric.get('measurement_object_type_label'),
                    description=metric.get('description') or metric.get('definition'),
                    source_table=metric.get('source_table'),
                    attributes=_scalar_attributes(metric.get('attributes'), metric.get('properties')),
                )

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
        label = _text(entry.get('label') or entry.get('name') or otype)
        key = node('object_type', [instance, otype], label,
                   description=description, source_table=source_table)
        if key:
            catalog[otype] = (key, entry)
            if _text(source_table):
                info = {
                    'object_type': otype,
                    'type_label': label or otype,
                    'source_table': _text(source_table),
                }
                table_to_type[info['source_table'].upper()] = info
                table_to_type.setdefault(info['source_table'].split('.')[-1].upper(), info)
    for key, entry in catalog.values():
        rel_lists = [
            *(entry['relations'] if isinstance(entry.get('relations'), list) else ()),
            *(entry['direct_relations'] if isinstance(entry.get('direct_relations'), list) else ()),
        ]
        src_otype = _text(entry.get('object_type') or entry.get('type') or entry.get('id'))
        for rel in rel_lists:
            if not isinstance(rel, dict) or not _text(rel.get('relation')):
                continue
            targets = rel.get('target_object_types')
            if not isinstance(targets, list):
                continue
            rel_field = _text(rel.get('source_field') or rel.get('field'))
            for target in targets:
                if isinstance(target, str) and target in catalog:
                    edge(key, catalog[target][0], rel['relation'], kind='type_relation',
                         field=rel_field)
                if src_otype and isinstance(target, str) and rel_field:
                    relations_by_type_field.setdefault((src_otype, rel_field.upper()), []).append({
                        'target_type': target,
                        'relation': _text(rel['relation']),
                        'field': rel_field,
                    })

    # Structured source_refs extraction (e.g. run_slice_view): strictly driven by registered catalog schema
    raw_source_refs = data.get('source_refs')
    if (
        isinstance(raw_source_refs, list)
        and table_to_type
        and data.get('status') in (None, 'ok', 'partial')
        and not data.get('ambiguous_candidates')
    ):
        raw_prov = content.get('provenance')
        prov = raw_prov if isinstance(raw_prov, dict) else {}
        ref_instance = (
            _text(prov.get('source_instance'))
            or _text(data.get('source_instance'))
            or (nodes[origin]['identity'][0] if origin else None)
            or schema_default_instance
            or 'catalog'
        )
        candidate_records = []
        for k, v in data.items():
            if k in ('source_refs', 'diagnostics', 'gaps', 'limitations'):
                continue
            if isinstance(v, dict):
                candidate_records.append(v)
            elif isinstance(v, list):
                for item in v[:50]:
                    if isinstance(item, dict):
                        candidate_records.append(item)

        records_by_kv = {}
        for rec in candidate_records:
            for rk, rv in rec.items():
                if not isinstance(rk, str):
                    continue
                val_txt = _scalar_id_text(rv)
                if val_txt:
                    records_by_kv.setdefault((rk.upper(), val_txt), []).append(rec)

        emitted_records = []
        emitted_by_type_id = {}
        for ref in raw_source_refs[:50]:
            if not isinstance(ref, dict):
                continue
            tbl_name = _text(ref.get('table'))
            pk = ref.get('primary_key')
            if not tbl_name or not isinstance(pk, dict) or len(pk) != 1:
                continue
            type_info = table_to_type.get(tbl_name.upper()) or table_to_type.get(tbl_name.split('.')[-1].upper())
            if not type_info:
                continue
            pk_col, raw_pk_val = next(iter(pk.items()))
            pk_val = _scalar_id_text(raw_pk_val)
            if not isinstance(pk_col, str) or not pk_val:
                continue
            matched_record = None
            matched_label = None
            for rec in records_by_kv.get((pk_col.upper(), pk_val), ()):
                for lbl_key in ('NAME', 'name', 'NAME_CHN', 'LABEL', 'label'):
                    candidate_lbl = _text(rec.get(lbl_key))
                    if candidate_lbl:
                        matched_record = rec
                        matched_label = candidate_lbl
                        break
                if matched_record is not None:
                    break
            if matched_record is None or not matched_label:
                continue
            nid = node(
                'object',
                [ref_instance, type_info['object_type'], pk_val],
                matched_label,
                type_label=type_info['type_label'],
                attributes=_extract_record_attributes(matched_record, pk_col),
                candidate=False,
            )
            if nid:
                nodes[nid].pop('candidate', None)
                emitted_by_type_id[(type_info['object_type'], pk_val)] = nid
                emitted_records.append((type_info['object_type'], type_info['source_table'], nid, matched_record))

        for src_type, src_table, src_nid, rec in emitted_records:
            for rk, rv in rec.items():
                if not isinstance(rk, str):
                    continue
                fk_val = _scalar_id_text(rv)
                if not fk_val:
                    continue
                for rel_def in relations_by_type_field.get((src_type, rk.upper()), ()):
                    tgt_nid = (
                        emitted_by_type_id.get((rel_def['target_type'], fk_val))
                        or existing_objects.get((rel_def['target_type'], fk_val))
                    )
                    if tgt_nid and tgt_nid != src_nid:
                        edge(src_nid, tgt_nid, rel_def['relation'], field=rel_def['field'], table=src_table)

    if nodes:
        return {'nodes': list(nodes.values()), 'edges': list(edges.values())}
    return None


def build_provenance(receipt, *, thread_id=None, attempt_id=None):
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
    return provenance


def merge_observed_document(existing_doc, existing_observed_at, item, provenance, observed_at):
    """Compute next (document, observed_at) or None when no update is required."""
    if existing_doc is not None:
        merged_receipts = _merge_receipts(existing_doc, provenance)
        upgrade_confirmed = bool(existing_doc.get('candidate')) and not item.get('candidate')
        if observed_at <= existing_observed_at:
            if upgrade_confirmed:
                upgraded = _merge_document(existing_doc, item)
                upgraded['source_receipt'] = merged_receipts[0]
                upgraded['source_receipts'] = merged_receipts
                return upgraded, existing_observed_at
            if existing_doc.get('source_receipts') != merged_receipts:
                updated = dict(existing_doc)
                updated['source_receipts'] = merged_receipts
                return updated, existing_observed_at
            return None
        incoming = {**item, 'source_receipt': merged_receipts[0], 'source_receipts': merged_receipts}
        incoming = _merge_document(existing_doc, incoming)
        incoming['source_receipt'] = merged_receipts[0]
        incoming['source_receipts'] = merged_receipts
        return incoming, observed_at
    receipts = _merge_receipts({}, provenance)
    return {**item, 'source_receipt': receipts[0], 'source_receipts': receipts}, observed_at


def project_map_page(rows, *, limit):
    result = {'nodes': [], 'edges': [], 'next_after': rows[limit - 1][0] if len(rows) > limit else None}
    for _, category, doc in rows[:limit]:
        cleaned_doc = dict(doc)
        if category == 'nodes' and 'attributes' in cleaned_doc:
            cleaned = _clean_stored_attributes(cleaned_doc.get('attributes'))
            if cleaned:
                cleaned_doc['attributes'] = cleaned
            else:
                cleaned_doc.pop('attributes', None)
        result[category].append(cleaned_doc)
    return result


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
        scope = (workspace, binding['connection_id'], binding['instance_id'])
        provenance = build_provenance(receipt, thread_id=thread_id, attempt_id=attempt_id)

        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            catalog_schema = _load_catalog_schema(db, scope)
            facts = directory_facts(content, catalog_schema=catalog_schema)
            if not facts:
                return
            for category, items in facts.items():
                for item in items:
                    existing = db.execute("""SELECT document, observed_at FROM map_item
                        WHERE workspace=? AND connection=? AND instance=? AND category=? AND identity=?""",
                        (*scope, category, item['id'])).fetchone()
                    existing_doc = json.loads(existing[0]) if existing else None
                    existing_obs = existing[1] if existing else ''
                    merged = merge_observed_document(
                        existing_doc, existing_obs, item, provenance, receipt['observed_at']
                    )
                    if merged is None:
                        continue
                    next_doc, next_obs = merged
                    db.execute("""INSERT INTO map_item
                        (workspace,connection,instance,category,identity,document,observed_at)
                        VALUES (?,?,?,?,?,?,?) ON CONFLICT(workspace,connection,instance,category,identity)
                        DO UPDATE SET document=excluded.document, observed_at=excluded.observed_at""",
                        (*scope, category, item['id'], json.dumps(next_doc, ensure_ascii=False), next_obs))

    def page(self, workspace, binding, after=0, limit=100):
        from contextlib import closing
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid map page')
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT seq, category, document FROM map_item
                WHERE workspace=? AND connection=? AND instance=? AND seq>? ORDER BY seq LIMIT ?""",
                (workspace, binding['connection_id'], binding['instance_id'], after, limit+1)).fetchall()
        return project_map_page([(seq, category, json.loads(document)) for seq, category, document in rows], limit=limit)

    def all_items(self, workspace, binding, limit=2000):
        """Read-only: the most recent bounded items, for advisory prior recall."""
        from contextlib import closing
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError('invalid map limit')
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT seq, category, document FROM map_item
                WHERE workspace=? AND connection=? AND instance=? ORDER BY seq DESC LIMIT ?""",
                (workspace, binding['connection_id'], binding['instance_id'], limit)).fetchall()
        rows.reverse()
        page = project_map_page([(seq, category, json.loads(document)) for seq, category, document in rows],
                                limit=max(1, len(rows)))
        return page['nodes'], page['edges']


def bootstrap_directory_observation(facts, *, observed_at=None):
    """Build a (content, receipt) observation pair from a gateway://directory-facts/v1 document."""
    if not isinstance(facts, dict) or facts.get('schema') != DIRECTORY_FACTS_SCHEMA:
        return None
    if not any(isinstance(facts.get(k), list) and facts[k] for k in ('object_types', 'objects', 'metrics')):
        return None
    digest = _identifier(facts)
    stamp = _text(observed_at, 128) or datetime.now(timezone.utc).isoformat()
    content = {'status': 'ok', 'data': {}, 'provenance': {'directory_facts': facts}}
    receipt = {
        'tool': DIRECTORY_FACTS_RESOURCE,
        'tool_call_id': f'bootstrap:{digest[:16]}',
        'observed_at': stamp,
        'output_sha256': digest,
    }
    return content, receipt
