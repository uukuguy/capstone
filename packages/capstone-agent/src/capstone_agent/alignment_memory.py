"""Collaborative alignment mode: public contracts, local card store and prior recall.

Prior knowledge from the discovery map and saved cards is advisory. It never
becomes Authority evidence. Recall is deterministic and bounded.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import datetime, timezone

CARD_SCHEMA = 'capstone-alignment-card/1'
CHECKPOINT_SCHEMA = 'capstone-alignment-checkpoint/2'
PRIOR_REQUEST_SCHEMA = 'capstone-alignment-prior-request/1'
CHECKPOINT_ID = re.compile(r'^acp_[a-f0-9]{20}$')
IDENTIFIER = re.compile(r'^[a-z0-9_-]{1,32}$')
MAX_CARDS_PER_SCOPE = 200
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f]')


def _text(value, name, limit, *, nullable=False):
    if value is None and nullable:
        return None
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or _CONTROL.search(value)):
        raise ValueError(f'{name} must be clean text of at most {limit} characters')
    return value.strip()


def _exact(value, required, optional=()):
    if (not isinstance(value, dict) or not set(required) <= set(value)
            or set(value) - set(required) - set(optional)):
        raise ValueError('alignment document fields do not match the contract')
    return value


def _items(value, name, minimum, maximum):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f'{name} must be a list of {minimum} to {maximum} items')
    return value


def checked_alignment_response(value) -> dict:
    """Validate the user's answer to one alignment checkpoint."""
    value = _exact(value, {'checkpoint_id', 'decisions'}, {'note', 'remember_card'})
    checkpoint_id = value['checkpoint_id']
    if not isinstance(checkpoint_id, str) or not CHECKPOINT_ID.fullmatch(checkpoint_id):
        raise ValueError('checkpoint_id is invalid')
    decisions = []
    for item in _items(value['decisions'], 'decisions', 0, 3):
        item = _exact(item, {'decision_id', 'title', 'option_ids', 'option_labels'})
        decision_id = item['decision_id']
        if (not isinstance(decision_id, str) or not IDENTIFIER.fullmatch(decision_id)
                or any(d['decision_id'] == decision_id for d in decisions)):
            raise ValueError('decision_id is invalid')
        option_ids = _items(item['option_ids'], 'option_ids', 1, 5)
        option_labels = _items(item['option_labels'], 'option_labels', 1, 5)
        if (len(option_ids) != len(option_labels)
                or any(not isinstance(oid, str) or not IDENTIFIER.fullmatch(oid) for oid in option_ids)
                or len(set(option_ids)) != len(option_ids)):
            raise ValueError('option selection is invalid')
        decisions.append({'decision_id': decision_id, 'title': _text(item['title'], 'title', 40),
                          'option_ids': list(option_ids),
                          'option_labels': [_text(label, 'option label', 40) for label in option_labels]})
    result = {'checkpoint_id': checkpoint_id, 'decisions': decisions}
    if value.get('note') is not None:
        result['note'] = _text(value['note'], 'note', 300)
    if 'remember_card' in value:
        if type(value['remember_card']) is not bool:
            raise ValueError('remember_card must be a boolean')
        result['remember_card'] = value['remember_card']
    if not decisions and (not result.get('note') or result.get('remember_card')):
        raise ValueError('A written clarification cannot save a choice')
    return result


_FENCE = re.compile(r'(?:^|\n)```capstone-alignment-checkpoint\r?\n([^\n]{1,32768})\r?\n```(?=\r?\n|$)')


def _valid_questions(card):
    """Check identifier, label and selection boundaries before looking up a submitted option."""
    try:
        questions = _items(card.get('decisions'), 'decisions', 1, 3)
        seen = set()
        for question in questions:
            _exact(question, {'id', 'title', 'options', 'multi_select', 'recommended'})
            key = question['id']
            if (not isinstance(key, str) or not IDENTIFIER.fullmatch(key) or key in seen
                    or type(question['multi_select']) is not bool):
                return False
            seen.add(key)
            _text(question['title'], 'title', 40)
            options = set()
            for option in _items(question['options'], 'options', 2, 5):
                _exact(option, {'id', 'label'}, {'hint'})
                name = option['id']
                if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in options:
                    return False
                options.add(name)
                _text(option['label'], 'label', 40)
            recommended = _items(question['recommended'], 'recommended', 0, 5 if question['multi_select'] else 1)
            if (any(not isinstance(item, str) or item not in options for item in recommended)
                    or len(set(recommended)) != len(recommended)):
                return False
    except ValueError:
        return False
    return True


def public_checkpoint(answer):
    """Parse display data only. An actionable question also requires bind_checkpoint."""
    from .answer_presentation import unique_fields

    if not isinstance(answer, str) or answer.count('```capstone-alignment-checkpoint') != 1:
        return None
    match = _FENCE.search(answer)
    if not match:
        return None
    try:
        card = json.loads(match.group(1), object_pairs_hook=unique_fields)
        _exact(card, {'schema', 'checkpoint_id', 'source_attempt_id', 'reason', 'summary', 'decisions'},
               {'confirmed_anchors', 'estimated_scope', 'remember_default'})
        _text(card['source_attempt_id'], 'source_attempt_id', 128)
        _text(card['summary'], 'summary', 180)
    except (ValueError, RecursionError):
        return None
    if (card['schema'] not in ('capstone-alignment-checkpoint/1', CHECKPOINT_SCHEMA)
            or card['reason'] not in ('ambiguity', 'cost_scope', 'gap_fallback')
            or not isinstance(card.get('checkpoint_id'), str)
            or not CHECKPOINT_ID.fullmatch(card['checkpoint_id']) or not _valid_questions(card)):
        return None
    return answer[:match.start()], card, answer[match.end():]


def _checkpoint(answer, attempt_id):
    parsed = public_checkpoint(answer)
    if parsed is None:
        return None
    card = parsed[1]
    return card if card['source_attempt_id'] == attempt_id and card['schema'] == CHECKPOINT_SCHEMA else None


def bind_checkpoint(payload, claim, phase, read_tool_end):
    """Only a completed alignment call can publish an actionable question."""
    payload.pop('alignment_checkpoint_id', None)
    if phase != 'completed' or (claim.submission or {}).get('work_mode') != 'aligned':
        return
    card = _checkpoint(payload.get('answer'), claim.attempt.attempt_id)
    if card is None:
        return
    end = read_tool_end()
    if (not end or end.get('native_type') != 'tool_execution_end' or end.get('tool_name') != 'agent_align_checkpoint'
            or end.get('is_error') is not False
            or not all(isinstance(end.get(key), str) and end[key] for key in ('task_id', 'tool_call_id'))):
        return
    identity = card.pop('checkpoint_id')
    try:
        material = json.dumps([end['task_id'], end['tool_call_id'], card], ensure_ascii=False,
                              separators=(',', ':'), allow_nan=False).encode()
    except (ValueError, RecursionError):
        return
    if identity == 'acp_' + hashlib.sha256(material).hexdigest()[:20]:
        payload['alignment_checkpoint_id'] = identity


def checks_pending_choice(submission, source, latest, terminal):
    """Bind the response to the current work before admitting a continuation."""
    reply = (submission or {}).get('alignment_response')
    if not reply:
        return True
    if not source or source != latest or not terminal or terminal.get('alignment_checkpoint_id') != reply['checkpoint_id']:
        return False
    card = _checkpoint(terminal.get('answer'), source)
    if not card or card['checkpoint_id'] != reply['checkpoint_id']:
        return False
    if not reply['decisions']:
        return bool(reply.get('note')) and not reply.get('remember_card')
    decisions = card.get('decisions')
    if not isinstance(decisions, list) or len(decisions) != len(reply['decisions']):
        return False
    answers = {d['decision_id']: d for d in reply['decisions']}
    for question in decisions:
        selected = answers.pop(question['id'], None)
        if not selected or question['title'] != selected['title']:
            return False
        if len(selected['option_ids']) != 1 and question.get('multi_select') is not True:
            return False
        options = {option['id']: option['label'] for option in question['options']}
        if [options.get(k) for k in selected['option_ids']] != selected['option_labels']:
            return False
    return not answers


def selection_receipt(submission, source):
    """Expose only the admitted IDs. Display labels come from the original question."""
    if (submission or {}).get('work_mode') != 'aligned':
        return {}
    reply = submission.get('alignment_response')
    if not reply:
        return {'work_mode': 'aligned'}
    return {'work_mode': 'aligned', 'alignment_choice': {
        'source_attempt_id': source, 'checkpoint_id': reply['checkpoint_id'],
        'decisions': [{'decision_id': d['decision_id'], 'option_ids': list(d['option_ids'])}
                      for d in reply['decisions']]}}


def checked_card_candidate(value) -> dict:
    """Validate a client-supplied card. The user explicitly chose to save it."""
    value = _exact(value, {'schema', 'intent_summary', 'decisions', 'anchors', 'source'}, {'note'})
    if value['schema'] != CARD_SCHEMA:
        raise ValueError('card schema is invalid')
    decisions = []
    for item in _items(value['decisions'], 'decisions', 1, 3):
        item = _exact(item, {'title', 'choice_labels'})
        decisions.append({'title': _text(item['title'], 'title', 40),
                          'choice_labels': [_text(label, 'choice label', 40)
                                            for label in _items(item['choice_labels'], 'choice_labels', 1, 5)]})
    anchors = []
    for item in _items(value['anchors'], 'anchors', 0, 6):
        item = _exact(item, {'label', 'value'})
        anchors.append({'label': _text(item['label'], 'anchor label', 20),
                        'value': _text(item['value'], 'anchor value', 60)})
    source = _exact(value['source'], {'thread_id', 'attempt_id', 'checkpoint_id'})
    for key in ('thread_id', 'attempt_id'):
        _text(source[key], key, 128)
    if not isinstance(source['checkpoint_id'], str) or not CHECKPOINT_ID.fullmatch(source['checkpoint_id']):
        raise ValueError('source checkpoint_id is invalid')
    result = {'schema': CARD_SCHEMA, 'intent_summary': _text(value['intent_summary'], 'intent_summary', 200),
              'decisions': decisions, 'anchors': anchors,
              'source': {key: source[key] for key in ('thread_id', 'attempt_id', 'checkpoint_id')}}
    if value.get('note') is not None:
        result['note'] = _text(value['note'], 'note', 300)
    return result


def checked_prior_request(value) -> dict:
    value = _exact(value, {'schema', 'workspace', 'binding', 'query'}, {'catalog_revision', 'source_instance', 'data_catalog_revision', 'schema_fingerprint'})
    if value['schema'] != PRIOR_REQUEST_SCHEMA:
        raise ValueError('prior request schema is invalid')
    binding = _exact(value['binding'], {'connection_id', 'instance_id'})
    result = {'workspace': _text(value['workspace'], 'workspace', 256),
              'binding': {key: _text(binding[key], key, 256) for key in ('connection_id', 'instance_id')},
              'query': _text(value['query'], 'query', 8192)}
    for key in ('catalog_revision', 'source_instance', 'data_catalog_revision', 'schema_fingerprint'):
        if key in value:
            result[key] = _text(value[key], key, 128)
    return result


def _scope(workspace, binding):
    if not isinstance(binding, Mapping):
        raise ValueError('binding is invalid')
    return (_text(workspace, 'workspace', 256), _text(binding.get('connection_id'), 'connection_id', 256),
            _text(binding.get('instance_id'), 'instance_id', 256))


def card_identity(scope, candidate) -> str:
    material = json.dumps([list(scope), candidate['intent_summary'], candidate['decisions']],
                          ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return 'card_' + hashlib.sha256(material.encode()).hexdigest()[:24]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SqliteAlignmentCardStore:
    """Workspace cards, isolated by workspace, connection and instance."""

    def __init__(self, path, *, max_cards=MAX_CARDS_PER_SCOPE):
        self.path = path
        self.max_cards = max_cards

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("""CREATE TABLE IF NOT EXISTS alignment_card (
            workspace TEXT NOT NULL, connection TEXT NOT NULL, instance TEXT NOT NULL,
            card_id TEXT NOT NULL, document TEXT NOT NULL, hit_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL, PRIMARY KEY (workspace, connection, instance, card_id))""")
        return db

    def save(self, workspace, binding, candidate) -> dict:
        scope = _scope(workspace, binding)
        candidate = checked_card_candidate(candidate)
        card_id = card_identity(scope, candidate)
        stamp = _now()
        document = {**candidate, 'card_id': card_id, 'updated_at': stamp}
        with closing(self._connect()) as db, db:
            db.execute("""INSERT INTO alignment_card (workspace, connection, instance, card_id, document, updated_at)
                VALUES (?,?,?,?,?,?) ON CONFLICT (workspace, connection, instance, card_id)
                DO UPDATE SET document=excluded.document, updated_at=excluded.updated_at""",
                (*scope, card_id, json.dumps(document, ensure_ascii=False), stamp))
            db.execute("""DELETE FROM alignment_card WHERE workspace=? AND connection=? AND instance=?
                AND card_id NOT IN (SELECT card_id FROM alignment_card
                    WHERE workspace=? AND connection=? AND instance=?
                    ORDER BY updated_at DESC, rowid DESC LIMIT ?)""",
                (*scope, *scope, self.max_cards))
            row = db.execute("""SELECT hit_count FROM alignment_card
                WHERE workspace=? AND connection=? AND instance=? AND card_id=?""", (*scope, card_id)).fetchone()
        return {**document, 'hit_count': row[0] if row else 0}

    def list(self, workspace, binding, limit=50) -> list[dict]:
        scope = _scope(workspace, binding)
        if type(limit) is not int or limit < 1:
            raise ValueError('invalid card limit')
        limit = min(limit, MAX_CARDS_PER_SCOPE)
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT document, hit_count FROM alignment_card
                WHERE workspace=? AND connection=? AND instance=?
                ORDER BY updated_at DESC, rowid DESC LIMIT ?""", (*scope, limit)).fetchall()
        return [{**json.loads(document), 'hit_count': hits} for document, hits in rows]

    def delete(self, workspace, binding, card_id) -> bool:
        scope = _scope(workspace, binding)
        with closing(self._connect()) as db, db:
            cursor = db.execute("""DELETE FROM alignment_card
                WHERE workspace=? AND connection=? AND instance=? AND card_id=?""", (*scope, str(card_id)))
        return cursor.rowcount > 0

    def touch(self, workspace, binding, card_ids) -> None:
        scope = _scope(workspace, binding)
        with closing(self._connect()) as db, db:
            for card_id in list(dict.fromkeys(card_ids))[:50]:
                db.execute("""UPDATE alignment_card SET hit_count = hit_count + 1
                    WHERE workspace=? AND connection=? AND instance=? AND card_id=?""", (*scope, str(card_id)))


# ---------------------------------------------------------------- recall

def _tokens(text) -> set[str]:
    lowered = str(text or '').lower()
    result = {token for token in re.findall(r'[a-z0-9]+', lowered) if len(token) >= 2}
    for run in re.findall(r'[\u4e00-\u9fff]+', lowered):
        result.update(run[index:index + 2] for index in range(len(run) - 1))
    return result


def _node_fields(doc):
    identity = doc.get('identity')
    parts = [part for part in identity if isinstance(part, str)] if isinstance(identity, list) else []
    attributes = doc.get('attributes')
    values = [value for value in attributes.values() if isinstance(value, str)] if isinstance(attributes, dict) else []
    label = str(doc.get('label') or '')
    rest = ' '.join([*parts, str(doc.get('type_label') or ''), str(doc.get('unit') or ''),
                     str(doc.get('description') or ''), *values])
    return label, rest


def _card_text(card):
    parts = [card.get('intent_summary', ''), card.get('note') or '']
    for decision in card.get('decisions', ()):
        parts.append(decision.get('title', ''))
        parts.extend(decision.get('choice_labels', ()))
    for anchor in card.get('anchors', ()):
        parts.extend((anchor.get('label', ''), anchor.get('value', '')))
    return ' '.join(str(part) for part in parts)


def _snapshot_node(doc):
    keys = ('id', 'kind', 'identity', 'label', 'type_label', 'unit', 'description', 'source_table', 'candidate')
    node = {key: doc[key] for key in keys if key in doc}
    attributes = doc.get('attributes')
    if isinstance(attributes, dict) and attributes:
        node['attributes'] = dict(list(attributes.items())[:12])
    return node


def _snapshot_card(card):
    keys = ('card_id', 'intent_summary', 'decisions', 'anchors', 'note', 'hit_count')
    return {key: card[key] for key in keys if key in card}


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())


def _node_line(doc, *, rich=False):
    label = str(doc.get('label') or '')
    identity = doc.get('identity')
    if not isinstance(identity, list):
        identity = []
    kind = doc.get('kind')
    if kind == 'object':
        kind_label = doc.get('type_label') or (identity[1] if len(identity) > 1 else '')
        code = identity[2] if len(identity) > 2 else ''
        return f'对象：{label}（{kind_label} · id={code}）'
    if kind == 'metric':
        unit = doc.get('unit')
        if rich:
            code = identity[2] if len(identity) > 2 else ''
            bits = [bit for bit in (f'id={code}' if code else '', unit or '', doc.get('source_table') or '') if bit]
            return f'指标：{label}（{" · ".join(bits)}）' if bits else f'指标：{label}'
        return f'指标：{label}（{unit}）' if unit else f'指标：{label}'
    if kind == 'object_type':
        if rich:
            table = doc.get('source_table') or ''
            otype = identity[1] if len(identity) > 1 else ''
            bits = [bit for bit in (otype, f'表={table}' if table else '') if bit]
            return f'对象域：{label}（{" · ".join(bits)}）' if bits else f'对象域：{label}'
        return f'类型：{label}'
    return f'节点：{label}'


def _recipe_text(recipe):
    parts = [recipe.get('title', ''), recipe.get('tool', ''), recipe.get('user_note') or '']
    for item in recipe.get('entity_anchors', ()):
        if isinstance(item, dict):
            parts.extend((item.get('label', ''), item.get('object_id', ''), item.get('object_type', '')))
    for item in recipe.get('metric_bindings', ()):
        if isinstance(item, dict):
            parts.extend((item.get('label', ''), item.get('measurement_id', ''), item.get('source_table', '')))
    tmpl = recipe.get('parameter_template')
    if isinstance(tmpl, dict):
        parts.extend(f'{k} {v}' for k, v in tmpl.items())
    return ' '.join(str(p) for p in parts if p)


def _quirk_text(quirk):
    parts = [quirk.get('title', ''), quirk.get('summary', ''), quirk.get('target', ''),
             quirk.get('tool', ''), quirk.get('quirk_type', ''), quirk.get('user_note') or '']
    return ' '.join(str(p) for p in parts if p)


def _recipe_line(recipe):
    stale = ' [待重验]' if recipe.get('status') == 'needs_revalidation' else ''
    pinned = ' [置顶]' if recipe.get('pinned') else ''
    anchors = '、'.join(
        f"{a.get('label')}({a.get('object_id')})" for a in (recipe.get('entity_anchors') or ())[:3] if isinstance(a, dict)
    )
    metrics = '、'.join(
        f"{m.get('measurement_id')}:{m.get('label')}" for m in (recipe.get('metric_bindings') or ())[:4] if isinstance(m, dict)
    )
    tmpl = recipe.get('parameter_template') or {}
    fields = ('object_ids', 'object_id', 'metric_id', 'data_source_id', 'method')
    ordered = [k for k in fields if k in tmpl] + [k for k in tmpl if k not in fields]
    params = ', '.join(f"{k}={tmpl[k]}" for k in ordered[:5])
    bits = [f"工具={recipe.get('tool')}"]
    if anchors:
        bits.append(f"对象={anchors}")
    if metrics:
        bits.append(f"指标={metrics}")
    if params:
        bits.append(f"参数={params}")
    note = f"；注：{recipe['user_note']}" if recipe.get('user_note') else ''
    return f"已验证配方{pinned}{stale}：{recipe.get('title')}（{'；'.join(bits)}；复用 {int(recipe.get('hit_count') or 1)} 次）{note}"


def _quirk_line(quirk):
    stale = ' [待重验]' if quirk.get('status') == 'needs_revalidation' else ''
    prefix = '避坑' if quirk.get('quirk_type') == 'pitfall' else '数据特征'
    note = f"；补充：{quirk['user_note']}" if quirk.get('user_note') else ''
    return f"{prefix}{stale}：{quirk.get('summary')}{note}"


def _snapshot_recipe(recipe):
    keys = ('id', 'title', 'tool', 'entity_anchors', 'metric_bindings', 'parameter_template',
            'sample_grain', 'hit_count', 'pinned', 'status', 'catalog_revision', 'user_note')
    return {key: recipe[key] for key in keys if key in recipe}


def _snapshot_quirk(quirk):
    keys = ('id', 'quirk_type', 'target', 'title', 'summary', 'tool', 'details',
            'observed_count', 'pinned', 'status', 'catalog_revision', 'user_note')
    return {key: quirk[key] for key in keys if key in quirk}


def _safe_prior_text(value, max_len: int) -> str:
    text = re.sub(r'[\r\n\t\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069<>{}]+', ' ', str(value or ''))
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > max_len:
        text = text[: max(1, max_len - 1)].rstrip() + '…'
    return text


def _hit_recipe(recipe: dict) -> dict:
    anchors = '、'.join(
        f"{a.get('label')}({a.get('object_id')})"
        for a in (recipe.get('entity_anchors') or ())[:3]
        if isinstance(a, dict) and a.get('label')
    )
    metrics = '、'.join(
        f"{m.get('measurement_id')}:{m.get('label')}"
        for m in (recipe.get('metric_bindings') or ())[:4]
        if isinstance(m, dict) and (m.get('measurement_id') or m.get('label'))
    )
    tmpl = recipe.get('parameter_template') or {}
    params = ', '.join(f"{k}={v}" for k, v in list(tmpl.items())[:4])
    bits = [f"工具 {recipe.get('tool')}"] if recipe.get('tool') else []
    if anchors:
        bits.append(f"对象 {anchors}")
    if metrics:
        bits.append(f"指标 {metrics}")
    if params:
        bits.append(f"参数 {params}")
    title = recipe.get('title') or recipe.get('tool') or '已验证配方'
    if tmpl.get('metric_id') and tmpl.get('data_source_id'):
        title = '量测取数配方'
        objects = tmpl.get('object_ids')
        ids = '、'.join(str(v) for v in objects[:3]) if isinstance(objects, list) else ''
        bits = [f"指标 {metrics or tmpl['metric_id']}", f"数据源 {tmpl['data_source_id']}"]
        if anchors or ids:
            bits.append(f"对象 {anchors or ids}")
    item: dict[str, str | int] = {
        'kind': 'recipe',
        'title': _safe_prior_text(title, 80),
        'detail': _safe_prior_text(' · '.join(bits) or '已验证查询路径', 180),
        'status': 'stale' if recipe.get('status') == 'needs_revalidation' else 'active',
    }
    hits = int(recipe.get('hit_count') or 1)
    if hits >= 1:
        item['hit_count'] = min(hits, 100000)
    return item


def _hit_card(card: dict) -> dict:
    choices = '；'.join(
        f"{decision['title']}={'、'.join(decision['choice_labels'])}"
        for decision in card.get('decisions', ())
        if isinstance(decision, dict) and decision.get('title')
    )
    item: dict[str, str | int] = {
        'kind': 'card',
        'title': _safe_prior_text(card.get('intent_summary') or '已确认口径', 80),
        'detail': _safe_prior_text(choices or card.get('note') or '历史口径约定', 180),
        'status': 'active',
    }
    hits = int(card.get('hit_count') or 0)
    if hits >= 1:
        item['hit_count'] = min(hits, 100000)
    return item


def _hit_quirk(quirk: dict) -> dict:
    summary = quirk.get('summary') or quirk.get('title') or '数据特征'
    note = f" · 补充：{quirk['user_note']}" if quirk.get('user_note') else ''
    return {
        'kind': 'quirk',
        'title': _safe_prior_text(quirk.get('title') or ('避坑提示' if quirk.get('quirk_type') == 'pitfall' else '数据特征'), 80),
        'detail': _safe_prior_text(f"{summary}{note}", 180),
        'status': 'stale' if quirk.get('status') == 'needs_revalidation' else 'active',
    }


def _semantic_node_key(doc: dict) -> tuple[str, str]:
    kind = str(doc.get('kind') or 'node')
    identity = doc.get('identity')
    if not isinstance(identity, list):
        identity = []
    if kind in {'object', 'metric'} and len(identity) > 2 and identity[2]:
        return (kind, str(identity[2]))
    if kind == 'object_type' and len(identity) > 1 and identity[1]:
        return (kind, str(identity[1]))
    return (kind, str(doc.get('label') or doc.get('id') or ''))


def _merge_duplicate_node(primary: dict, duplicate: dict) -> dict:
    """Merge complementary metadata (e.g. unit from SG_SYS_MEAS_B + domain table from SG_CON_PWRGRID_B)."""
    merged = dict(primary)
    if not merged.get('unit') and duplicate.get('unit'):
        merged['unit'] = duplicate['unit']
    p_table = str(merged.get('source_table') or '')
    d_table = str(duplicate.get('source_table') or '')
    if d_table and (not p_table or ('SYS_MEAS' in p_table.upper() and 'SYS_MEAS' not in d_table.upper())):
        merged['source_table'] = d_table
    if not merged.get('type_label') and duplicate.get('type_label'):
        merged['type_label'] = duplicate['type_label']
    return merged


def _select_balanced_atlas_nodes(matched: list[dict], *, limit: int = 8) -> list[dict]:
    """Deduplicate by semantic identity (merging unit/table) and balance objects with metrics."""
    deduped: list[dict] = []
    index_by_key: dict[tuple[str, str], int] = {}
    for doc in matched:
        key = _semantic_node_key(doc)
        if key in index_by_key:
            idx = index_by_key[key]
            deduped[idx] = _merge_duplicate_node(deduped[idx], doc)
        else:
            index_by_key[key] = len(deduped)
            deduped.append(doc)
    objects = [doc for doc in deduped if doc.get('kind') == 'object']
    others = [doc for doc in deduped if doc.get('kind') != 'object']
    if objects and others:
        picked_objects = objects[:3]
        picked_ids = {doc['id'] for doc in picked_objects}
        rest = [doc for doc in deduped if doc['id'] not in picked_ids]
        return [*picked_objects, *rest[: max(0, limit - len(picked_objects))]]
    return deduped[:limit]


def _hit_atlas_node(doc: dict) -> dict:
    label = str(doc.get('label') or '')
    identity = doc.get('identity')
    if not isinstance(identity, list):
        identity = []
    raw_kind = doc.get('kind')
    kind = raw_kind if raw_kind in {'object', 'metric', 'object_type'} else 'object'
    if kind == 'object':
        kind_label = doc.get('type_label') or (identity[1] if len(identity) > 1 else '')
        code = identity[2] if len(identity) > 2 else ''
        bits = [bit for bit in (kind_label, f'id={code}' if code else '') if bit]
    elif kind == 'metric':
        code = identity[2] if len(identity) > 2 else ''
        bits = [bit for bit in (f'id={code}' if code else '', doc.get('unit') or '', doc.get('source_table') or '') if bit]
    else:
        otype = identity[1] if len(identity) > 1 else ''
        table = doc.get('source_table') or ''
        bits = [bit for bit in (otype, f'表={table}' if table else '') if bit]
    return {
        'kind': kind,
        'title': _safe_prior_text(label, 80),
        'detail': _safe_prior_text(' · '.join(bits) or kind, 180),
    }


def _hit_atlas_edge(edge: dict, labels: dict) -> dict:
    src = labels.get(edge.get('source'), '')
    tgt = labels.get(edge.get('target'), '')
    rel = str(edge.get('relation') or '')
    field = f" [{edge['field']}]" if edge.get('field') else ''
    return {
        'kind': 'relation',
        'title': _safe_prior_text(f"{src} → {tgt}", 80),
        'detail': _safe_prior_text(f"关系：{rel}{field}", 180),
    }


def recall_prior(map_nodes, map_edges, cards, query_text, *, recipes=None, quirks=None,
                 source_instance: str | None = None, data_catalog_revision: str | None = None,
                 schema_fingerprint: str | None = None, prior_bytes=2800, snapshot_bytes=49152) -> dict:
    """Return advisory prior text, structured prior_hits, and a bounded in-memory snapshot."""
    from .gateway_instance_dossier import experience_current

    def admitted(items):
        return [item for item in items or () if isinstance(item, dict) and experience_current(
            item, source_instance=source_instance, data_catalog_revision=data_catalog_revision,
            schema_fingerprint=schema_fingerprint)]

    # Filter before ranking and the workspace-memory snapshot. Pinning never
    # turns a stale recipe into a current one.
    layered = recipes is not None or quirks is not None
    recipes, quirks = admitted(recipes), admitted(quirks)
    if source_instance:
        scoped_nodes = [
            doc for doc in (map_nodes or ())
            if isinstance(doc, dict) and isinstance(doc.get('identity'), list)
            and doc['identity'] and str(doc['identity'][0]) == source_instance
        ]
        scoped_ids = {doc['id'] for doc in scoped_nodes if doc.get('id')}
        map_nodes = scoped_nodes
        map_edges = [
            edge for edge in (map_edges or ())
            if isinstance(edge, dict) and edge.get('source') in scoped_ids and edge.get('target') in scoped_ids
        ]
    query = _tokens(query_text)
    scored = []
    for doc in map_nodes or ():
        if not isinstance(doc, dict) or not doc.get('id') or not doc.get('label'):
            continue
        label, rest = _node_fields(doc)
        score = 3 * len(query & _tokens(label)) + len(query & _tokens(rest))
        if score:
            scored.append((score * (1.0 if doc.get('candidate') else 1.5), doc))
    scored.sort(key=lambda item: (-item[0], str(item[1].get('label')), str(item[1]['id'])))
    matched = [doc for _, doc in scored]
    matched_ids = {doc['id'] for doc in matched}
    rest_nodes = sorted((doc for doc in map_nodes or ()
                         if isinstance(doc, dict) and doc.get('id') and doc.get('label') and doc['id'] not in matched_ids),
                        key=lambda doc: (bool(doc.get('candidate')), str(doc.get('label')), str(doc['id'])))
    snapshot_nodes = [*matched, *rest_nodes][:200]

    card_scored = []
    for card in cards or ():
        if not isinstance(card, dict) or not card.get('card_id'):
            continue
        base = len(query & _tokens(_card_text(card)))
        if base:
            card_scored.append((base + math.log1p(max(0, int(card.get('hit_count') or 0))), card))
    card_scored.sort(key=lambda item: (-item[0], str(item[1]['card_id'])))
    matched_cards = [card for _, card in card_scored]
    other_cards = [card for card in cards or ()
                   if isinstance(card, dict) and card.get('card_id')
                   and card['card_id'] not in {item['card_id'] for item in matched_cards}]
    snapshot_cards = [*matched_cards, *other_cards][:20]

    # Older templates can have IDs without searchable entity labels. Join only
    # exact names from this source for ranking. Never promote them to run evidence.
    named_ids = {n['identity'][2] for n in map_nodes or () if isinstance(n, dict)
                 and n.get('kind') == 'object' and not n.get('candidate')
                 and isinstance(n.get('identity'), list) and len(n['identity']) == 3
                 and isinstance(n['identity'][2], str) and isinstance(n.get('label'), str)
                 and len(n['label']) >= 2 and n['label'] in query_text}
    recipe_scored = []
    for recipe in recipes or ():
        if not isinstance(recipe, dict) or not recipe.get('id'):
            continue
        base = len(query & _tokens(_recipe_text(recipe)))
        template = recipe.get('parameter_template')
        if isinstance(template, dict):
            ids = template.get('object_ids')
            if isinstance(ids, list) and any(isinstance(i, str) and i in named_ids for i in ids):
                base += 4
        if base or recipe.get('pinned'):
            weight = (base * 1.5) + (2.0 if recipe.get('pinned') else 0.0) + math.log1p(max(0, int(recipe.get('hit_count') or 1)))
            recipe_scored.append((weight, recipe))
    recipe_scored.sort(key=lambda item: (-item[0], str(item[1]['id'])))
    matched_recipes = [item for _, item in recipe_scored]
    other_recipes = [r for r in recipes or ()
                     if isinstance(r, dict) and r.get('id') and r['id'] not in {m['id'] for m in matched_recipes}]
    snapshot_recipes = [*matched_recipes, *other_recipes][:30]

    matched_recipe_targets = {
        m.get('measurement_id')
        for r in matched_recipes[:3]
        for m in (r.get('metric_bindings') or ())
        if isinstance(m, dict) and m.get('measurement_id')
    }
    matched_recipe_tools = {r.get('tool') for r in matched_recipes[:3] if r.get('tool')}

    quirk_scored = []
    for quirk in quirks or ():
        if not isinstance(quirk, dict) or not quirk.get('id'):
            continue
        base = len(query & _tokens(_quirk_text(quirk)))
        linked = (quirk.get('target') in matched_recipe_targets) or (quirk.get('tool') in matched_recipe_tools)
        if base or linked or quirk.get('pinned'):
            weight = base + (2.0 if linked else 0.0) + (1.5 if quirk.get('pinned') else 0.0)
            quirk_scored.append((weight, quirk))
    quirk_scored.sort(key=lambda item: (-item[0], str(item[1]['id'])))
    matched_quirks = [item for _, item in quirk_scored]
    other_quirks = [q for q in quirks or ()
                    if isinstance(q, dict) and q.get('id') and q['id'] not in {m['id'] for m in matched_quirks}]
    snapshot_quirks = [*matched_quirks, *other_quirks][:30]

    labels = {doc['id']: str(doc.get('label')) for doc in snapshot_nodes}
    snapshot_edges = [edge for edge in map_edges or ()
                      if isinstance(edge, dict) and edge.get('source') in labels and edge.get('target') in labels][:400]

    # Track (line_text, bucket, hit_payload, card_id_or_None) so deduplication
    # and prior_bytes truncation keep prior_text and prior_hits 100% consistent.
    seen_lines: set[str] = set()
    dynamic_entries: list[tuple[str, str, dict, str | None]] = []
    for card in matched_cards[:3]:
        choices = '；'.join(f"{decision['title']}={'、'.join(decision['choice_labels'])}"
                            for decision in card.get('decisions', ()))
        line = f"口径卡：{card.get('intent_summary')}；选择：{choices}"
        if line not in seen_lines:
            seen_lines.add(line)
            dynamic_entries.append((line, 'experience', _hit_card(card), card['card_id']))
    for recipe in matched_recipes[:3]:
        line = _recipe_line(recipe)
        if line not in seen_lines:
            seen_lines.add(line)
            dynamic_entries.append((line, 'experience', _hit_recipe(recipe), None))
    for quirk in matched_quirks[:4]:
        line = _quirk_line(quirk)
        if line not in seen_lines:
            seen_lines.add(line)
            dynamic_entries.append((line, 'experience', _hit_quirk(quirk), None))

    atlas_entries: list[tuple[str, str, dict, str | None]] = []
    top_nodes: list[dict] = []
    for doc in _select_balanced_atlas_nodes(matched, limit=8):
        line = _node_line(doc, rich=layered)
        if line in seen_lines:
            continue
        seen_lines.add(line)
        top_nodes.append(doc)
        atlas_entries.append((line, 'atlas', _hit_atlas_node(doc), None))
    top_ids = {doc['id'] for doc in top_nodes}
    edge_count = 0
    for edge in snapshot_edges:
        if edge_count >= 6:
            break
        if edge.get('source') in top_ids and edge.get('target') in top_ids and edge.get('relation'):
            field = f" [{edge['field']}]" if layered and edge.get('field') else ''
            line = f"关系：{labels[edge['source']]} —{edge['relation']}{field}→ {labels[edge['target']]}"
            if line in seen_lines:
                continue
            seen_lines.add(line)
            edge_count += 1
            atlas_entries.append((line, 'atlas', _hit_atlas_edge(edge, labels), None))

    planned: list[tuple[str, str | None, dict | None, str | None]] = []
    if layered:
        if dynamic_entries:
            planned.append(('【本空间已验证经验】', None, None, None))
            planned.extend(dynamic_entries)
        if atlas_entries:
            planned.append(('【国调 Atlas 目录底座】', None, None, None))
            planned.extend(atlas_entries)
    else:
        planned.extend(dynamic_entries)
        planned.extend(atlas_entries)

    prior_lines: list[str] = []
    shown_card_ids: list[str] = []
    exp_hits: list[dict] = []
    atlas_hits: list[dict] = []
    used = 0
    for line, bucket, hit_item, card_id in planned:
        cost = len(line.encode()) + 1
        if used + cost > prior_bytes:
            break
        prior_lines.append(line)
        used += cost
        if card_id:
            shown_card_ids.append(card_id)
        if bucket == 'experience' and hit_item is not None and len(exp_hits) < 6:
            exp_hits.append(hit_item)
        elif bucket == 'atlas' and hit_item is not None and len(atlas_hits) < 8:
            atlas_hits.append(hit_item)
    while prior_lines and prior_lines[-1].startswith('【') and prior_lines[-1].endswith('】'):
        prior_lines.pop()

    prior_hits = {
        'counts': {
            'recipes': sum(1 for item in exp_hits if item['kind'] == 'recipe'),
            'cards': sum(1 for item in exp_hits if item['kind'] == 'card'),
            'quirks': sum(1 for item in exp_hits if item['kind'] == 'quirk'),
            'atlas': len(atlas_hits),
        },
        'experience': exp_hits,
        'atlas': atlas_hits,
    }

    snapshot = {'nodes': [_snapshot_node(doc) for doc in snapshot_nodes],
                'edges': [{key: edge[key] for key in ('source', 'target', 'kind', 'relation', 'field') if key in edge}
                          for edge in snapshot_edges],
                'cards': [_snapshot_card(card) for card in snapshot_cards],
                'recipes': [_snapshot_recipe(r) for r in snapshot_recipes],
                'quirks': [_snapshot_quirk(q) for q in snapshot_quirks]}
    while _size(snapshot) > snapshot_bytes and (snapshot['nodes'] or snapshot['cards'] or snapshot['recipes'] or snapshot['quirks']):
        if len(snapshot['nodes']) > 20:
            del snapshot['nodes'][-max(1, len(snapshot['nodes']) // 5):]
        elif len(snapshot['quirks']) > 6:
            snapshot['quirks'].pop()
        elif len(snapshot['recipes']) > 6:
            snapshot['recipes'].pop()
        elif snapshot['cards']:
            snapshot['cards'].pop()
        elif snapshot['quirks']:
            snapshot['quirks'].pop()
        elif snapshot['recipes']:
            snapshot['recipes'].pop()
        else:
            snapshot['nodes'].pop()
        kept = {node['id'] for node in snapshot['nodes']}
        snapshot['edges'] = [edge for edge in snapshot['edges'] if edge['source'] in kept and edge['target'] in kept]
    return {'prior_text': '\n'.join(prior_lines), 'snapshot': snapshot,
            'card_ids': shown_card_ids, 'prior_hits': prior_hits}
