from uuid import uuid4

from service import ApiError
from sheet.bounds import make_bounds


def ensure_paper_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS papers (
            paper_id TEXT PRIMARY KEY,
            width TEXT NOT NULL,
            height TEXT NOT NULL,
            orientation TEXT NOT NULL,
            session_id TEXT NOT NULL,
            mount_id TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL CHECK (state IN ('available', 'drawing', 'delivered')),
            ticket_id TEXT UNIQUE,
            delivery_id TEXT UNIQUE,
            CHECK (
                (state = 'available' AND ticket_id IS NULL AND delivery_id IS NULL) OR
                (state = 'drawing' AND ticket_id IS NOT NULL AND delivery_id IS NULL) OR
                (state = 'delivered' AND ticket_id IS NOT NULL AND delivery_id IS NOT NULL)
            )
        )
    ''')


def get_paper(db, paper_id):
    row = db.execute('SELECT * FROM papers WHERE paper_id = ?', (paper_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_paper', paper_id=paper_id)
    width, height = int(row['width']), int(row['height'])
    bounds = make_bounds(width, height, row['orientation'])
    return {
        'paper_id': paper_id, 'width': width, 'height': height,
        'orientation': bounds.orientation, 'bounds': bounds.as_json(),
        'mount': {'session_id': row['session_id'], 'mount_id': row['mount_id']},
        'state': row['state'], 'ticket_id': row['ticket_id'], 'delivery_id': row['delivery_id'],
    }


def register_paper(db, paper_id, bounds, session_id):
    db.execute('''
        INSERT INTO papers (paper_id, width, height, orientation, session_id, mount_id, state)
        VALUES (?, ?, ?, ?, ?, ?, 'available') ON CONFLICT(paper_id) DO NOTHING
    ''', (paper_id, str(bounds.width), str(bounds.height), bounds.orientation, session_id, uuid4().hex))
    paper = get_paper(db, paper_id)
    if (paper['width'], paper['height'], paper['orientation']) != (
        bounds.width, bounds.height, bounds.orientation
    ):
        raise ApiError(409, 'paper_specification_conflict', paper_id=paper_id)
    return paper
