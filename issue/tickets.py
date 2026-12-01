from issue.freeze import get_release
from issue.payload import make_ticket_payload, read_ticket_payload
from service import ApiError, json_text, json_value, transaction
from sheet.mount import fixed_paper, require_mounted_paper
from sheet.session import reserve_paper


def ensure_ticket_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id TEXT PRIMARY KEY,
            paper_id TEXT NOT NULL UNIQUE REFERENCES papers(paper_id),
            release_id TEXT NOT NULL REFERENCES releases(release_id),
            payload TEXT NOT NULL
        )
    ''')


def issue_ticket(db, ticket_id, paper_id, release_id):
    with transaction(db):
        paper = require_mounted_paper(db, paper_id)
        release = get_release(db, release_id)
        existing = db.execute('SELECT * FROM tickets WHERE ticket_id = ?', (ticket_id,)).fetchone()
        if existing is not None:
            if (existing['paper_id'], existing['release_id']) != (paper_id, release_id):
                raise ApiError(409, 'ticket_conflict', ticket_id=ticket_id)
            return read_ticket_payload(json_value(existing['payload']))
        fields = ('width', 'height', 'orientation')
        if any(paper[field] != release['paper'][field] for field in fields):
            raise ApiError(409, 'ticket_paper_specification_conflict', paper_id=paper_id, release_id=release_id)
        payload = make_ticket_payload(ticket_id, fixed_paper(paper), release)
        reserve_paper(db, paper_id, ticket_id)
        db.execute('INSERT INTO tickets VALUES (?, ?, ?, ?)', (
            ticket_id, paper_id, release_id, json_text(payload.as_json()),
        ))
        return payload


def get_ticket(db, ticket_id):
    row = db.execute('SELECT payload FROM tickets WHERE ticket_id = ?', (ticket_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_ticket', ticket_id=ticket_id)
    return read_ticket_payload(json_value(row['payload']))
