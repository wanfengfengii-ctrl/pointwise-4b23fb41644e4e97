from issue.payload import read_ticket_payload
from service import ApiError, json_value


def ensure_plot_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS plot_tasks (
            task_id TEXT PRIMARY KEY,
            ticket_id TEXT NOT NULL UNIQUE,
            paper_id TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL,
            ink_count INTEGER NOT NULL DEFAULT 0 CHECK (ink_count >= 0)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS attempts (
            attempt_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES plot_tasks(task_id),
            stroke_id TEXT NOT NULL,
            outcome TEXT CHECK (outcome IN ('inked', 'empty'))
        )
    ''')
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS one_in_flight_per_task
        ON attempts(task_id) WHERE outcome IS NULL
    ''')


def _decode_task(row):
    if row is None:
        return None
    return {
        'task_id': row['task_id'], 'ink_count': row['ink_count'],
        'ticket': read_ticket_payload(json_value(row['payload'])),
    }


def get_task(db, task_id):
    row = db.execute('SELECT * FROM plot_tasks WHERE task_id = ?', (task_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_task', task_id=task_id)
    return _decode_task(row)


def get_task_by_ticket(db, ticket_id):
    return _decode_task(db.execute('SELECT * FROM plot_tasks WHERE ticket_id = ?', (ticket_id,)).fetchone())


def get_attempt(db, attempt_id):
    return db.execute('SELECT * FROM attempts WHERE attempt_id = ?', (attempt_id,)).fetchone()


def get_in_flight_attempt(db, task_id):
    return db.execute('SELECT * FROM attempts WHERE task_id = ? AND outcome IS NULL', (task_id,)).fetchone()
