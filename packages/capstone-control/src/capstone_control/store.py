"""Atomic aggregate storage. Callbacks never perform external execution."""
from copy import deepcopy
from functools import partial
from threading import RLock

from .events import build_event, event_page, page_bounds


class MemoryStore:
    def __init__(self, *, execution_lane='default'):
        self._lock = RLock()
        self._values = {}
        self._events = {}
        self._lanes = {}
        self.execution_lane = execution_lane

    def transact(self, workspace, goal_id, change, *, event=None):
        with self._lock:
            key = (workspace, goal_id)
            current = deepcopy(self._values.get(key))
            updated, result = change(deepcopy(current))
            recorded = build_event(current, updated, event)
            saved, receipt = deepcopy(updated), deepcopy(result)
            records = self._events.get(key, [])
            if recorded is not None:
                records = [*records, recorded]
            self._values[key] = saved
            self._events[key] = records
            self._lanes.setdefault(key, self.execution_lane)
            return receipt

    def read_events(self, workspace, goal_id, *, after=0, limit=50, through=None):
        with self._lock:
            through = page_bounds(self._values[(workspace, goal_id)].get('_event_sequence', 0), after, limit, through)
            records = self._events.get((workspace, goal_id), [])
            rows = [e for e in records if after < e['sequence'] <= through][:limit + 1]
            first = records[0] if records and records[0]['sequence'] <= through else None
            last = next((e for e in reversed(records) if e['sequence'] <= through), None)
            return deepcopy(event_page(workspace, goal_id, rows, first, last, after, limit, through))

    def read(self, workspace, goal_id):
        with self._lock:
            return deepcopy(self._values[(workspace, goal_id)])

    def active_missions_for_thread(self, workspace, thread_id):
        with self._lock:
            return sorted(goal_id for (owner, goal_id), goal in self._values.items()
                if owner == workspace and goal.get('_mission', {}).get('origin', {}).get('thread_id') == thread_id
                and goal['state'] not in {'accepted', 'cancelled'}
                and not (goal['state'] == 'delivered' and goal.get('reason') == 'partial_delivery'))[:2]

    def list(self, workspace=None, limit=128, *, after=None, active_only=False, include_missions=True, missions_only=False, execution_lane=None):
        with self._lock:
            return deepcopy([value for (owner, goal_id), value in sorted(self._values.items(),
                key=lambda item: (item[0][1], item[0][0]))
                if (workspace is None or workspace == owner)
                and (after is None or goal_id > after)
                and (execution_lane is None or self._lanes.get((owner, goal_id), 'default') == execution_lane)
                and (include_missions or '_mission' not in value)
                and (not missions_only or '_mission' in value)
                and (not active_only or value['state'] in ACTIVE_STATES)][:limit])


class PostgresStore:
    """Control owns its table and connection, never Agent ledger rows."""
    def __init__(self, dsn, *, execution_lane='default'):
        self.dsn = dsn
        self.execution_lane = execution_lane
        import psycopg
        from psycopg import sql
        from psycopg.rows import DictRow, dict_row
        from .postgres_pool import PostgresConnectionPool

        self._pool = PostgresConnectionPool(partial(psycopg.Connection[DictRow].connect, dsn,
                                                   row_factory=dict_row, connect_timeout=3))
        # The index and query must use the same fixed predicate so PostgreSQL
        # can select the partial index even for a generic prepared plan.
        self._active_predicate = sql.SQL("document->>'state'=ANY({}::text[])").format(
            sql.Literal(sorted(ACTIVE_STATES)))

    def connect(self):
        return self._pool.connection()

    def initialize(self):
        from psycopg import sql

        with self.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-control-schema/1'))")
            connection.execute('''CREATE TABLE IF NOT EXISTS capstone_control_goals (
                workspace text NOT NULL, goal_id text NOT NULL,
                document jsonb NOT NULL, PRIMARY KEY(workspace, goal_id))''')
            connection.execute('''ALTER TABLE capstone_control_goals
                ADD COLUMN IF NOT EXISTS execution_lane text NOT NULL DEFAULT 'default' ''')
            connection.execute(sql.SQL('''CREATE INDEX IF NOT EXISTS capstone_control_active_goal_idx
                ON capstone_control_goals (goal_id, workspace) WHERE {}''').format(self._active_predicate))
            connection.execute(sql.SQL('''CREATE INDEX IF NOT EXISTS capstone_control_active_lane_goal_idx
                ON capstone_control_goals (execution_lane, goal_id, workspace) WHERE {}''').format(self._active_predicate))
            connection.execute("""CREATE INDEX IF NOT EXISTS capstone_control_mission_origin_idx
                ON capstone_control_goals (workspace, (document#>>'{_mission,origin,thread_id}'), goal_id)
                WHERE document#>>'{_mission,origin,thread_id}' IS NOT NULL""")
            connection.execute('''CREATE TABLE IF NOT EXISTS capstone_control_operations (
                workspace text NOT NULL, goal_id text NOT NULL, operation_id text NOT NULL,
                document jsonb NOT NULL, PRIMARY KEY(workspace, goal_id, operation_id),
                FOREIGN KEY(workspace, goal_id) REFERENCES capstone_control_goals(workspace, goal_id)
                ON DELETE CASCADE)''')
            connection.execute('''CREATE TABLE IF NOT EXISTS capstone_control_events (
                workspace text NOT NULL, goal_id text NOT NULL, sequence bigint NOT NULL,
                document jsonb NOT NULL, PRIMARY KEY(workspace, goal_id, sequence),
                FOREIGN KEY(workspace, goal_id) REFERENCES capstone_control_goals(workspace, goal_id)
                ON DELETE CASCADE)''')

    def transact(self, workspace, goal_id, change, *, event=None):
        from psycopg.types.json import Jsonb
        with self.connect() as connection:
            connection.execute('''INSERT INTO capstone_control_goals
                (workspace,goal_id,document,execution_lane) VALUES (%s,%s,'{}'::jsonb,%s)
                ON CONFLICT DO NOTHING''', (workspace, goal_id, self.execution_lane))
            row = connection.execute('''SELECT document FROM capstone_control_goals
                WHERE workspace=%s AND goal_id=%s FOR UPDATE''', (workspace, goal_id)).fetchone()
            current = row['document'] or None
            operation_id = (event or {}).get('operation_id')
            previous = None
            if current is not None:
                # Move legacy receipts under the same aggregate lock. Failure
                # of this transition rolls the migration back with its event.
                legacy = current.pop('_operations', {})
                if legacy:
                    connection.execute('''INSERT INTO capstone_control_operations
                        (workspace,goal_id,operation_id,document)
                        SELECT %s,%s,key,value FROM jsonb_each(%s::jsonb)''',
                        (workspace, goal_id, Jsonb(legacy)))
                if operation_id is not None:
                    previous = connection.execute('''SELECT document FROM capstone_control_operations
                        WHERE workspace=%s AND goal_id=%s AND operation_id=%s''',
                        (workspace, goal_id, operation_id)).fetchone()
                current['_operations'] = {operation_id: previous['document']} if previous else {}
            updated, result = change(deepcopy(current))
            operations = updated.pop('_operations', {})
            if operations and previous is None:
                if operation_id is None or set(operations) != {operation_id}:
                    raise ValueError('Control operation receipt identity mismatch')
                connection.execute('''INSERT INTO capstone_control_operations
                    (workspace,goal_id,operation_id,document) VALUES (%s,%s,%s,%s)''',
                    (workspace, goal_id, operation_id, Jsonb(operations[operation_id])))
            recorded = build_event(current, updated, event)
            if recorded is not None:
                connection.execute('''INSERT INTO capstone_control_events
                    (workspace,goal_id,sequence,document) VALUES (%s,%s,%s,%s)''',
                    (workspace, goal_id, recorded['sequence'], Jsonb(recorded)))
            connection.execute('''UPDATE capstone_control_goals AS goal SET document=candidate.document
                FROM (VALUES (%s::jsonb)) AS candidate(document)
                WHERE goal.workspace=%s AND goal.goal_id=%s
                AND goal.document IS DISTINCT FROM candidate.document''',
                (Jsonb(updated), workspace, goal_id))
            return deepcopy(result)

    def read_events(self, workspace, goal_id, *, after=0, limit=50, through=None):
        with self.connect() as connection:
            row = connection.execute('''SELECT COALESCE(document->'_event_sequence', '0'::jsonb) AS high
                FROM capstone_control_goals
                WHERE workspace=%s AND goal_id=%s''', (workspace, goal_id)).fetchone()
            if row is None:
                raise KeyError(goal_id)
            through = page_bounds(row['high'], after, limit, through)
            rows = connection.execute('''SELECT document FROM capstone_control_events
                WHERE workspace=%s AND goal_id=%s AND sequence>%s AND sequence<=%s
                ORDER BY sequence LIMIT %s''', (workspace, goal_id, after, through, limit + 1)).fetchall()
            first = connection.execute('''SELECT document FROM capstone_control_events
                WHERE workspace=%s AND goal_id=%s AND sequence<=%s
                ORDER BY sequence LIMIT 1''', (workspace, goal_id, through)).fetchone()
            last = connection.execute('''SELECT document FROM capstone_control_events
                WHERE workspace=%s AND goal_id=%s AND sequence<=%s
                ORDER BY sequence DESC LIMIT 1''', (workspace, goal_id, through)).fetchone()
            return event_page(workspace, goal_id, [r['document'] for r in rows],
                              first['document'] if first else None,
                              last['document'] if last else None, after, limit, through)

    def read(self, workspace, goal_id):
        with self.connect() as connection:
            row = connection.execute('''SELECT document - '_operations' AS document FROM capstone_control_goals
                WHERE workspace=%s AND goal_id=%s''', (workspace, goal_id)).fetchone()
            if row is None:
                raise KeyError(goal_id)
            return row['document']

    def list(self, workspace=None, limit=128, *, after=None, active_only=False, include_missions=True, missions_only=False, execution_lane=None):
        from psycopg import sql

        state_filter = sql.SQL('AND {}').format(self._active_predicate) if active_only else sql.SQL('')
        lane_filter = sql.SQL('AND execution_lane=%s') if execution_lane is not None else sql.SQL('')
        query = sql.SQL('''SELECT document - '_operations' AS document FROM capstone_control_goals
            WHERE (%s::text IS NULL OR workspace=%s)
            AND (%s::text IS NULL OR goal_id>%s)
            {}
            {}
            AND (%s OR NOT (document ? '_mission'))
            AND (NOT %s OR (document ? '_mission'))
            ORDER BY goal_id,workspace LIMIT %s''').format(state_filter, lane_filter)
        params = (workspace, workspace, after, after,
                  *((execution_lane,) if execution_lane is not None else ()),
                  include_missions, missions_only, limit)
        with self.connect() as connection:
            rows = connection.execute(query, params).fetchall()
            return [row['document'] for row in rows]

    def active_missions_for_thread(self, workspace, thread_id):
        with self.connect() as connection:
            rows = connection.execute("""SELECT goal_id FROM capstone_control_goals
                WHERE workspace=%s AND document#>>'{_mission,origin,thread_id}'=%s
                AND document->>'state' NOT IN ('accepted','cancelled')
                AND NOT (document->>'state' = 'delivered' AND coalesce(document->>'reason', '') = 'partial_delivery')
                ORDER BY goal_id LIMIT 2""", (workspace, thread_id)).fetchall()
            return [row['goal_id'] for row in rows]


ACTIVE_STATES = {'planning', 'waiting_review', 'ready', 'running', 'waiting', 'pausing', 'cancelling', 'revising'}
