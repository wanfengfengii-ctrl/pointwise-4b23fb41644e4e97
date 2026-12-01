from uuid import uuid4

from plot.advance import get_next_stroke
from plot.journal import get_in_flight_attempt, get_task, get_task_by_ticket
from service import ApiError, json_text, transaction


def accept_pickup(db, ticket, mounted_paper_id):
    if mounted_paper_id != ticket.paper_id:
        raise ApiError(409, 'pickup_wrong_paper', paper_id=mounted_paper_id, ticket_id=ticket.ticket_id)
    with transaction(db):
        existing = get_task_by_ticket(db, ticket.ticket_id)
        document = json_text(ticket.as_json())
        if existing is not None:
            if json_text(existing['ticket'].as_json()) != document:
                raise ApiError(409, 'pickup_payload_conflict', ticket_id=ticket.ticket_id)
            return existing['task_id']
        occupied = db.execute('SELECT ticket_id FROM plot_tasks WHERE paper_id = ?', (mounted_paper_id,)).fetchone()
        if occupied is not None:
            raise ApiError(409, 'plot_paper_occupied', paper_id=mounted_paper_id, ticket_id=occupied['ticket_id'])
        task_id = 'task-' + uuid4().hex
        db.execute('INSERT INTO plot_tasks (task_id, ticket_id, paper_id, payload) VALUES (?, ?, ?, ?)', (
            task_id, ticket.ticket_id, mounted_paper_id, document,
        ))
        return task_id


def read_pickup_result(db, task_id):
    with transaction(db, write=False):
        task = get_task(db, task_id)
        ticket = task['ticket']
        in_flight = get_in_flight_attempt(db, task_id)
        return {
            'task_id': task_id, 'ticket_id': ticket.ticket_id,
            'paper_id': ticket.paper_id, 'release_id': ticket.release_id,
            'next_stroke_id': get_next_stroke(task),
            'in_flight_attempt_id': in_flight['attempt_id'] if in_flight is not None else None,
            'ink_count': task['ink_count'],
        }
