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
CHECKPOINT_SCHEMA = 'capstone-alignment-checkpoint/1'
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
        if not isinstance(decision_id, str) or not IDENTIFIER.fullmatch(decision_id):
            raise ValueError('decision_id is invalid')
        option_ids = _items(item['option_ids'], 'option_ids', 1, 5)
        option_labels = _items(item['option_labels'], 'option_labels', 1, 5)
        if (len(option_ids) != len(option_labels) or len(set(option_ids)) != len(option_ids)
                or any(not isinstance(oid, str) or not IDENTIFIER.fullmatch(oid) for oid in option_ids)):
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
    return result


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
    value = _exact(value, {'schema', 'workspace', 'binding', 'query'})
    if value['schema'] != PRIOR_REQUEST_SCHEMA:
        raise ValueError('prior request schema is invalid')
    binding = _exact(value['binding'], {'connection_id', 'instance_id'})
    return {'workspace': _text(value['workspace'], 'workspace', 256),
            'binding': {key: _text(binding[key], key, 256) for key in ('connection_id', 'instance_id')},
            'query': _text(value['query'], 'query', 8192)}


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


def _node_line(doc):
    label = str(doc.get('label') or '')
    identity = doc.get('identity') if isinstance(doc.get('identity'), list) else []
    kind = doc.get('kind')
    if kind == 'object':
        kind_label = doc.get('type_label') or (identity[1] if len(identity) > 1 else '')
        code = identity[2] if len(identity) > 2 else ''
        return f'对象：{label}（{kind_label} · id={code}）'
    if kind == 'metric':
        unit = doc.get('unit')
        return f'指标：{label}（{unit}）' if unit else f'指标：{label}'
    if kind == 'object_type':
        return f'类型：{label}'
    return f'节点：{label}'


def recall_prior(map_nodes, map_edges, cards, query_text, *, prior_bytes=2400, snapshot_bytes=32768) -> dict:
    """Return advisory prior text and a bounded in-memory snapshot."""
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

    labels = {doc['id']: str(doc.get('label')) for doc in snapshot_nodes}
    snapshot_edges = [edge for edge in map_edges or ()
                      if isinstance(edge, dict) and edge.get('source') in labels and edge.get('target') in labels][:400]

    lines = []
    used_cards = matched_cards[:3]
    for card in used_cards:
        choices = '；'.join(f"{decision['title']}={'、'.join(decision['choice_labels'])}"
                            for decision in card.get('decisions', ()))
        lines.append(f"口径卡：{card.get('intent_summary')}；选择：{choices}")
    top_nodes = matched[:8]
    lines.extend(_node_line(doc) for doc in top_nodes)
    top_ids = {doc['id'] for doc in top_nodes}
    for edge in snapshot_edges:
        if len([line for line in lines if line.startswith('关系：')]) >= 6:
            break
        if edge.get('source') in top_ids and edge.get('target') in top_ids and edge.get('relation'):
            lines.append(f"关系：{labels[edge['source']]} —{edge['relation']}→ {labels[edge['target']]}")
    prior_lines, used = [], 0
    for line in lines:
        cost = len(line.encode()) + 1
        if used + cost > prior_bytes:
            break
        prior_lines.append(line)
        used += cost

    snapshot = {'nodes': [_snapshot_node(doc) for doc in snapshot_nodes],
                'edges': [{key: edge[key] for key in ('source', 'target', 'kind', 'relation', 'field') if key in edge}
                          for edge in snapshot_edges],
                'cards': [_snapshot_card(card) for card in snapshot_cards]}
    while _size(snapshot) > snapshot_bytes and (snapshot['nodes'] or snapshot['cards']):
        if len(snapshot['nodes']) > 20:
            del snapshot['nodes'][-max(1, len(snapshot['nodes']) // 5):]
        elif snapshot['cards']:
            snapshot['cards'].pop()
        else:
            snapshot['nodes'].pop()
        kept = {node['id'] for node in snapshot['nodes']}
        snapshot['edges'] = [edge for edge in snapshot['edges'] if edge['source'] in kept and edge['target'] in kept]
    shown_cards = sum(1 for line in prior_lines if line.startswith('口径卡：'))
    return {'prior_text': '\n'.join(prior_lines), 'snapshot': snapshot,
            'card_ids': [card['card_id'] for card in used_cards[:shown_cards]]}
