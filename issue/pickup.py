from issue.tickets import get_ticket
from service import ApiError, json_text, transaction


def ensure_pickup_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS pickup_confirmations (
            ticket_id TEXT PRIMARY KEY REFERENCES tickets(ticket_id),
            task_id TEXT NOT NULL UNIQUE
        )
    ''')


def get_pickup_payload(db, presented):
    signed = get_ticket(db, presented.ticket_id)
    if json_text(signed.as_json()) != json_text(presented.as_json()):
        raise ApiError(409, 'pickup_payload_conflict', ticket_id=presented.ticket_id)
    return signed


def confirmed_task(db, ticket_id):
    row = db.execute('SELECT task_id FROM pickup_confirmations WHERE ticket_id = ?', (ticket_id,)).fetchone()
    return row['task_id'] if row is not None else None


def confirm_pickup(db, ticket_id, task_id, paper_id, release_id):
    with transaction(db):
        ticket = get_ticket(db, ticket_id)
        if (ticket.paper_id, ticket.release_id) != (paper_id, release_id):
            raise ApiError(409, 'pickup_binding_conflict', ticket_id=ticket_id)
        existing = confirmed_task(db, ticket_id)
        if existing is not None and existing != task_id:
            raise ApiError(409, 'pickup_task_conflict', ticket_id=ticket_id)
        other_ticket = db.execute('SELECT ticket_id FROM pickup_confirmations WHERE task_id = ?', (task_id,)).fetchone()
        if other_ticket is not None and other_ticket['ticket_id'] != ticket_id:
            raise ApiError(409, 'pickup_task_conflict', ticket_id=ticket_id)
        if existing is None:
            db.execute('INSERT INTO pickup_confirmations VALUES (?, ?)', (ticket_id, task_id))
        return {'ticket_id': ticket_id, 'task_id': task_id, 'paper_id': paper_id, 'release_id': release_id}
