from service import ApiError
from sheet.catalog import get_paper


def reserve_paper(db, paper_id, ticket_id):
    changed = db.execute('''
        UPDATE papers SET state = 'drawing', ticket_id = ?
        WHERE paper_id = ? AND state = 'available'
    ''', (ticket_id, paper_id)).rowcount
    if changed != 1:
        paper = get_paper(db, paper_id)
        raise ApiError(409, 'paper_occupied', paper_id=paper_id, ticket_id=paper['ticket_id'])


def mark_paper_delivered(db, paper_id, ticket_id, delivery_id):
    changed = db.execute('''
        UPDATE papers SET state = 'delivered', delivery_id = ?
        WHERE paper_id = ? AND ticket_id = ? AND state = 'drawing'
    ''', (delivery_id, paper_id, ticket_id)).rowcount
    if changed != 1:
        raise ApiError(409, 'paper_delivery_conflict', paper_id=paper_id, ticket_id=ticket_id)
