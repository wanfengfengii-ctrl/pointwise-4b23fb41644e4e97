from uuid import uuid4

from plot.journal import get_task_by_ticket
from service import ApiError, json_text, json_value, transaction


def ensure_receipt_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS first_receipts (
            receipt_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES plot_tasks(task_id),
            stroke_id TEXT NOT NULL,
            attempt_id TEXT NOT NULL UNIQUE REFERENCES attempts(attempt_id),
            position INTEGER NOT NULL CHECK (position > 0),
            document TEXT NOT NULL,
            UNIQUE (task_id, stroke_id),
            UNIQUE (task_id, position)
        )
    ''')


def append_first_receipt(db, task, attempt_id, stroke, position):
    ticket = task['ticket']
    receipt = {
        'receipt_id': 'receipt-' + uuid4().hex, 'task_id': task['task_id'],
        'ticket_id': ticket.ticket_id, 'paper_id': ticket.paper_id, 'release_id': ticket.release_id,
        'attempt_id': attempt_id, 'stroke_id': stroke['stroke_id'], 'position': position,
        'start': stroke['start'], 'end': stroke['end'], 'color': stroke['color'],
    }
    db.execute('INSERT INTO first_receipts VALUES (?, ?, ?, ?, ?, ?)', (
        receipt['receipt_id'], task['task_id'], stroke['stroke_id'], attempt_id, position, json_text(receipt),
    ))
    return receipt


def get_first_receipt(db, task_id, stroke_id):
    row = db.execute('SELECT document FROM first_receipts WHERE task_id = ? AND stroke_id = ?', (
        task_id, stroke_id,
    )).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_first_receipt', task_id=task_id, stroke_id=stroke_id)
    return json_value(row['document'])


def read_ticket_receipts(db, ticket_id):
    with transaction(db, write=False):
        task = get_task_by_ticket(db, ticket_id)
        if task is None:
            raise ApiError(404, 'plot_ticket_unclaimed', ticket_id=ticket_id)
        rows = db.execute('SELECT document FROM first_receipts WHERE task_id = ? ORDER BY position', (
            task['task_id'],
        ))
        ticket = task['ticket']
        return {
            'task_id': task['task_id'], 'ticket_id': ticket_id, 'paper_id': ticket.paper_id,
            'release_id': ticket.release_id, 'receipts': [json_value(row['document']) for row in rows],
        }
