from uuid import uuid4

from draft.revisions import load_verified_revision
from service import ApiError, json_text, json_value, transaction


def ensure_release_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS releases (
            release_id TEXT PRIMARY KEY,
            draft_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            document TEXT NOT NULL,
            FOREIGN KEY (draft_id, revision) REFERENCES draft_revisions(draft_id, revision)
        )
    ''')


def freeze_draft(db, draft_id):
    with transaction(db):
        version = load_verified_revision(db, draft_id)
        if not version['order']:
            raise ApiError(422, 'empty_draft', draft_id=draft_id, stroke_ids=[])
        release_id = 'r-' + uuid4().hex
        release = {'release_id': release_id, **version}
        db.execute('INSERT INTO releases VALUES (?, ?, ?, ?)', (
            release_id, draft_id, version['revision'], json_text(release),
        ))
        return release


def get_release(db, release_id):
    row = db.execute('SELECT document FROM releases WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_release', release_id=release_id)
    return json_value(row['document'])
