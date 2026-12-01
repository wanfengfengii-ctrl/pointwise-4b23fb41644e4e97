"""Local handoff records kept by each plotting station.

The source (甲台) and the destination (乙台) use separate databases, so each
side keeps its own handoff row.  The teacher keeps the shared final view.
"""
from service import ApiError, json_text, json_value


def ensure_handoff_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS handoffs (
            handoff_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('source', 'destination')),
            ticket_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            detach_id TEXT,
            source_task_id TEXT,
            destination_task_id TEXT,
            old_attempt_id TEXT,
            old_stroke_id TEXT,
            early_attempt_id TEXT,
            old_outcome TEXT CHECK (old_outcome IN ('inked', 'empty')),
            old_receipt TEXT,
            pending_outcome TEXT CHECK (pending_outcome IN ('inked', 'empty')),
            document TEXT NOT NULL,
            PRIMARY KEY (handoff_id, role),
            UNIQUE (ticket_id, role)
        )
    ''')


def _decode(row):
    if row is None:
        return None
    value = json_value(row['document'])
    value.update({
        'role': row['role'], 'detach_id': row['detach_id'],
        'source_task_id': row['source_task_id'], 'destination_task_id': row['destination_task_id'],
        'old_attempt_id': row['old_attempt_id'], 'old_stroke_id': row['old_stroke_id'],
        'early_attempt_id': row['early_attempt_id'], 'old_outcome': row['old_outcome'],
        'old_receipt': json_value(row['old_receipt']) if row['old_receipt'] is not None else None,
        'pending_outcome': row['pending_outcome'],
    })
    return value


def get_handoff(db, handoff_id, role):
    row = db.execute('SELECT * FROM handoffs WHERE handoff_id = ? AND role = ?', (
        handoff_id, role,
    )).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_handoff', handoff_id=handoff_id)
    return _decode(row)


def find_handoff(db, handoff_id, role, *, missing_ok=False):
    row = db.execute('SELECT * FROM handoffs WHERE handoff_id = ? AND role = ?', (
        handoff_id, role,
    )).fetchone()
    if row is None and not missing_ok:
        raise ApiError(404, 'unknown_handoff', handoff_id=handoff_id)
    return _decode(row)


def handoff_for_ticket(db, ticket_id, role):
    row = db.execute('SELECT * FROM handoffs WHERE ticket_id = ? AND role = ?', (
        ticket_id, role,
    )).fetchone()
    return _decode(row)


def insert_handoff(db, record):
    db.execute('''
        INSERT INTO handoffs (
            handoff_id, role, ticket_id, paper_id, detach_id, source_task_id,
            destination_task_id, old_attempt_id, old_stroke_id, early_attempt_id,
            old_outcome, old_receipt, pending_outcome, document
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        record['handoff_id'], record['role'], record['ticket_id'], record['paper_id'],
        record.get('detach_id'), record.get('source_task_id'), record.get('destination_task_id'),
        record['old_attempt_id'], record['old_stroke_id'], record.get('early_attempt_id'),
        record.get('old_outcome'),
        json_text(record['old_receipt']) if record.get('old_receipt') is not None else None,
        record.get('pending_outcome'), json_text(record['document']),
    ))


def update_handoff(db, handoff_id, role, **fields):
    if not fields:
        return
    assignments = []
    values = []
    for key, value in fields.items():
        if key == 'old_receipt':
            value = json_text(value) if value is not None else None
        assignments.append(f'{key} = ?')
        values.append(value)
    values.extend((handoff_id, role))
    db.execute(f'UPDATE handoffs SET {", ".join(assignments)} WHERE handoff_id = ? AND role = ?', values)
