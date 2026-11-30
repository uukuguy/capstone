"""Rebuildable resource read model. Durable Thread events remain authoritative."""
from psycopg.types.json import Jsonb

# Static SQL literals share the same predicate across the partial index and reads.
_EVENT_TYPES_SQL = "'resource_upload_started','resource_part_reserved','resource_part_stored','resource_upload_cancelled','resource_published','command_accepted'"

SCHEMA = f"""
CREATE INDEX IF NOT EXISTS capstone_resource_events_revision_idx
    ON capstone_thread_events (thread_id,event_seq DESC)
    WHERE event_type IN ({_EVENT_TYPES_SQL});
CREATE TABLE IF NOT EXISTS capstone_resource_projection_cursors (
    thread_id text PRIMARY KEY REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    event_seq integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS capstone_resource_uploads (
    thread_id text NOT NULL REFERENCES capstone_resource_projection_cursors(thread_id) ON DELETE CASCADE,
    upload_id text NOT NULL,
    metadata jsonb NOT NULL,
    published_seq integer,
    PRIMARY KEY (thread_id, upload_id)
);
CREATE TABLE IF NOT EXISTS capstone_resource_parts (
    thread_id text NOT NULL,
    upload_id text NOT NULL,
    part_index integer NOT NULL,
    metadata jsonb NOT NULL,
    stored boolean NOT NULL DEFAULT false,
    PRIMARY KEY (thread_id, upload_id, part_index),
    FOREIGN KEY (thread_id, upload_id) REFERENCES capstone_resource_uploads(thread_id, upload_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS capstone_resource_uploads_page_idx
    ON capstone_resource_uploads (thread_id,published_seq) WHERE published_seq IS NOT NULL;
CREATE TABLE IF NOT EXISTS capstone_resource_verifications (
    thread_id text NOT NULL,
    upload_id text NOT NULL,
    operation jsonb NOT NULL,
    lease_token text,
    available_at timestamptz DEFAULT clock_timestamp(),
    PRIMARY KEY (thread_id, upload_id),
    FOREIGN KEY (thread_id, upload_id) REFERENCES capstone_resource_uploads(thread_id,upload_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS capstone_resource_verification_pending_idx
    ON capstone_resource_verifications (available_at,thread_id,upload_id)
    WHERE available_at IS NOT NULL;
"""


def admit_verification(connection, thread, uid, operation):
    connection.execute('''INSERT INTO capstone_resource_verifications (thread_id,upload_id,operation)
        VALUES (%s,%s,%s) ON CONFLICT (thread_id,upload_id) DO NOTHING''',
        (thread, uid, Jsonb(operation)))
    return verification_status(connection, thread, uid)


def verification_status(connection, thread, uid):
    row = connection.execute('''SELECT operation FROM capstone_resource_verifications
        WHERE thread_id=%s AND upload_id=%s''', (thread, uid)).fetchone()
    return row['operation'] if row else None


def cancel_verification(connection, thread, uid, state):
    connection.execute('''UPDATE capstone_resource_verifications
        SET available_at=NULL, lease_token=NULL, operation=operation || %s
        WHERE thread_id=%s AND upload_id=%s AND available_at IS NOT NULL''',
        (Jsonb({'state': state}), thread, uid))


def claim_verification(connection, token, lease_seconds):
    return connection.execute('''WITH candidate AS (
        SELECT thread_id,upload_id FROM capstone_resource_verifications
        WHERE available_at <= statement_timestamp()
        ORDER BY available_at,thread_id,upload_id LIMIT 1 FOR UPDATE SKIP LOCKED
    )
    UPDATE capstone_resource_verifications job
    SET lease_token=%s, available_at=clock_timestamp() + %s * interval '1 second',
        operation=operation || '{"state":"running"}'::jsonb
    FROM candidate
    WHERE (job.thread_id,job.upload_id)=(candidate.thread_id,candidate.upload_id)
    RETURNING job.thread_id,job.upload_id,job.operation,job.lease_token''',
        (token, lease_seconds)).fetchone()


def renew_verification(connection, claim, lease_seconds):
    return connection.execute('''UPDATE capstone_resource_verifications
        SET available_at=clock_timestamp() + %s * interval '1 second'
        WHERE thread_id=%s AND upload_id=%s AND lease_token=%s
          AND available_at > clock_timestamp()''',
        (lease_seconds, claim['thread_id'], claim['upload_id'], claim['lease_token'])).rowcount == 1


def settle_verification(connection, claim, state):
    return connection.execute('''UPDATE capstone_resource_verifications
        SET available_at=NULL, lease_token=NULL, operation=operation || %s
        WHERE thread_id=%s AND upload_id=%s AND lease_token=%s
          AND available_at > clock_timestamp()''',
        (Jsonb({'state': state}), claim['thread_id'], claim['upload_id'], claim['lease_token'])).rowcount == 1


def synchronize(connection, thread):
    """Advance in Thread-then-cursor lock order, with no object storage I/O.

    Callers already mutating a Thread keep their existing transaction. Readers
    use the same lock order, including foreign-key checks on first creation.
    Cursor and rows commit together, including recovery from old event-only data.
    """
    fast = connection.execute(
        '''SELECT t.last_event_seq, c.event_seq
           FROM capstone_threads t
           LEFT JOIN capstone_resource_projection_cursors c ON c.thread_id = t.thread_id
           WHERE t.thread_id = %s''',
        (thread,),
    ).fetchone()
    if fast is None:
        raise ValueError('upload not found in this session')
    if fast['event_seq'] is not None and fast['event_seq'] >= fast['last_event_seq']:
        return
    row = connection.execute('SELECT last_event_seq FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread,)).fetchone()
    if row is None:
        raise ValueError('upload not found in this session')
    connection.execute('INSERT INTO capstone_resource_projection_cursors (thread_id) VALUES (%s) ON CONFLICT DO NOTHING', (thread,))
    cursor = connection.execute('SELECT event_seq FROM capstone_resource_projection_cursors WHERE thread_id=%s FOR UPDATE', (thread,)).fetchone()['event_seq']
    target = row['last_event_seq']
    while cursor < target:
        events = connection.execute(f'''SELECT event_seq,event_type,payload FROM capstone_thread_events
            WHERE thread_id=%s AND event_seq>%s AND event_seq<=%s
            AND event_type IN ({_EVENT_TYPES_SQL}) ORDER BY event_seq LIMIT 256''', (thread, cursor, target)).fetchall()
        if not events:
            break
        for event in events:
            _apply(connection, thread, event)
        cursor = events[-1]['event_seq']
        connection.execute('UPDATE capstone_resource_projection_cursors SET event_seq=%s WHERE thread_id=%s', (cursor, thread))
    if cursor < target:
        # The locked Thread head includes irrelevant events. Mark that tail as
        # consumed without fetching its bodies on every subsequent resource read.
        connection.execute('UPDATE capstone_resource_projection_cursors SET event_seq=%s WHERE thread_id=%s', (target, thread))


def _apply(connection, thread, event):
    kind, p = event['event_type'], event['payload']
    uid = p.get('upload_id')
    if kind == 'resource_upload_started':
        connection.execute('INSERT INTO capstone_resource_uploads (thread_id,upload_id,metadata) VALUES (%s,%s,%s)',
                           (thread, uid, Jsonb({**p, 'initial_draft': p.get('draft', False), 'state': 'uploading'})))
    elif kind in ('resource_part_reserved', 'resource_part_stored'):
        connection.execute('''INSERT INTO capstone_resource_parts (thread_id,upload_id,part_index,metadata,stored)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT (thread_id,upload_id,part_index)
            DO UPDATE SET stored=capstone_resource_parts.stored OR EXCLUDED.stored''',
            (thread, uid, p['index'], Jsonb(p), kind == 'resource_part_stored'))
    elif kind == 'resource_upload_cancelled':
        connection.execute('UPDATE capstone_resource_uploads SET metadata=metadata || %s WHERE thread_id=%s AND upload_id=%s',
                           (Jsonb({'state': p['state']}), thread, uid))
    elif kind == 'resource_published':
        connection.execute('UPDATE capstone_resource_uploads SET metadata=metadata || %s,published_seq=%s WHERE thread_id=%s AND upload_id=%s',
                           (Jsonb({'state': 'complete', 'resource': p['resource']}), event['event_seq'], thread, uid))
    elif kind == 'command_accepted':
        for ref in p.get('attachment_refs', []):
            version = p.get('attachment_versions', {}).get(ref, 1)
            connection.execute("""UPDATE capstone_resource_uploads SET metadata=metadata || %s
                WHERE thread_id=%s AND metadata->'resource'->>'resource_id'=%s
                  AND metadata->'resource'->>'version'=%s""",
                (Jsonb({'draft': False}), thread, ref, str(version)))


def state(connection, thread, uid, *, part_index=None, include_parts=True):
    synchronize(connection, thread)
    row = connection.execute('SELECT metadata FROM capstone_resource_uploads WHERE thread_id=%s AND upload_id=%s', (thread, uid)).fetchone()
    if row is None:
        raise ValueError('upload not found in this session')
    result = {**row['metadata'], 'parts': {}, 'reserved': {}}
    if include_parts:
        query = 'SELECT metadata,stored FROM capstone_resource_parts WHERE thread_id=%s AND upload_id=%s'
        args = (thread, uid)
        if part_index is not None:
            query += ' AND part_index=%s'
            args += (part_index,)
        for part in connection.execute(query, args):
            p = part['metadata']
            result['reserved'][p['index']] = p
            if part['stored']:
                result['parts'][p['index']] = p
    return result


def version_upload(connection, thread, resource_id, version):
    synchronize(connection, thread)
    row = connection.execute("""SELECT upload_id FROM capstone_resource_uploads
        WHERE thread_id=%s AND metadata->'resource'->>'resource_id'=%s
        AND metadata->'resource'->>'version'=%s""", (thread, resource_id, str(version))).fetchone()
    return row['upload_id'] if row else None


def states(connection, thread, *, published_only=True):
    synchronize(connection, thread)
    query = 'SELECT metadata FROM capstone_resource_uploads WHERE thread_id=%s'
    if published_only:
        query += ' AND published_seq IS NOT NULL'
    query += ' ORDER BY published_seq NULLS LAST,upload_id'
    return [row['metadata'] for row in connection.execute(query, (thread,))]


def page(connection, thread, draft, after, limit):
    synchronize(connection, thread)
    revision = connection.execute(f"""SELECT COALESCE(MAX(event_seq),0) AS revision FROM capstone_thread_events
        WHERE thread_id=%s AND event_type IN ({_EVENT_TYPES_SQL})""", (thread,)).fetchone()['revision']
    rows = connection.execute("""SELECT item.metadata,item.published_seq FROM capstone_resource_uploads item
        WHERE item.thread_id=%s AND item.published_seq>%s AND item.metadata->>'state'='complete'
        AND COALESCE((item.metadata->>'draft')::boolean,false)=%s
        AND NOT EXISTS (SELECT 1 FROM capstone_resource_uploads newer
            WHERE newer.thread_id=item.thread_id AND newer.published_seq>item.published_seq
            AND newer.metadata->'resource'->>'resource_id'=item.metadata->'resource'->>'resource_id')
        ORDER BY item.published_seq LIMIT %s""", (thread, after, draft, limit+1)).fetchall()
    return revision, [(row['published_seq'], row['metadata']['resource']) for row in rows]
