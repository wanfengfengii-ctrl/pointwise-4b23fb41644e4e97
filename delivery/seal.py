from delivery.coverage import check_coverage
from delivery.intake import fetch_plot_evidence
from delivery.lookup import read_delivery_by_id, read_delivery_by_paper
from issue.pickup import confirmed_task
from issue.tickets import get_ticket
from service import ApiError, json_text, transaction
from sheet.session import mark_paper_delivered


def ensure_delivery_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS deliveries (
            delivery_id TEXT PRIMARY KEY,
            paper_id TEXT NOT NULL UNIQUE REFERENCES papers(paper_id),
            ticket_id TEXT NOT NULL UNIQUE REFERENCES tickets(ticket_id),
            release_id TEXT NOT NULL REFERENCES releases(release_id),
            document TEXT NOT NULL
        )
    ''')


def _already_delivered(db, delivery_id, ticket):
    existing = read_delivery_by_id(db, delivery_id, missing_ok=True)
    if existing is not None:
        if existing['ticket_id'] != ticket.ticket_id:
            raise ApiError(409, 'delivery_number_conflict', delivery_id=delivery_id)
        return existing
    sealed = read_delivery_by_paper(db, ticket.paper_id, missing_ok=True)
    if sealed is not None:
        raise ApiError(409, 'paper_already_delivered', delivery_id=sealed['delivery_id'])
    return None


def seal_delivery(db, delivery_id, ticket_id, plot_url):
    previous = read_delivery_by_id(db, delivery_id, missing_ok=True)
    if previous is not None:
        if previous['ticket_id'] != ticket_id:
            raise ApiError(409, 'delivery_number_conflict', delivery_id=delivery_id)
        return previous
    ticket = get_ticket(db, ticket_id)
    existing = _already_delivered(db, delivery_id, ticket)
    if existing is not None:
        return existing
    evidence = fetch_plot_evidence(plot_url, ticket_id)
    receipts = check_coverage(ticket, evidence)
    with transaction(db):
        existing = _already_delivered(db, delivery_id, ticket)
        if existing is not None:
            return existing
        if confirmed_task(db, ticket_id) != evidence['task_id']:
            raise ApiError(409, 'delivery_pickup_unconfirmed', ticket_id=ticket_id)
        document = {
            'delivery_id': delivery_id, 'paper_id': ticket.paper_id, 'ticket_id': ticket_id,
            'release_id': ticket.release_id, 'receipts': receipts,
        }
        db.execute('INSERT INTO deliveries VALUES (?, ?, ?, ?, ?)', (
            delivery_id, ticket.paper_id, ticket_id, ticket.release_id, json_text(document),
        ))
        mark_paper_delivered(db, ticket.paper_id, ticket_id, delivery_id)
        return document
