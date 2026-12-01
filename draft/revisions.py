from service import ApiError, json_text, json_value


def ensure_draft_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS drafts (
            draft_id TEXT PRIMARY KEY,
            paper_id TEXT NOT NULL REFERENCES papers(paper_id),
            current_revision INTEGER NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS draft_revisions (
            draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
            revision INTEGER NOT NULL,
            document TEXT NOT NULL,
            PRIMARY KEY (draft_id, revision)
        )
    ''')


def save_revision(db, draft_id, paper, strokes, order, *, create=False):
    if create:
        revision = 1
        db.execute('INSERT INTO drafts VALUES (?, ?, ?)', (draft_id, paper['paper_id'], revision))
    else:
        previous = db.execute('SELECT * FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
        if previous is None:
            raise ApiError(404, 'unknown_draft', draft_id=draft_id)
        if previous['paper_id'] != paper['paper_id']:
            raise ApiError(409, 'draft_paper_conflict', draft_id=draft_id)
        revision = previous['current_revision'] + 1
    document = {
        'draft_id': draft_id, 'revision': revision, 'paper': paper, 'strokes': strokes, 'order': order,
    }
    db.execute('INSERT INTO draft_revisions VALUES (?, ?, ?)', (draft_id, revision, json_text(document)))
    if not create:
        db.execute('UPDATE drafts SET current_revision = ? WHERE draft_id = ?', (revision, draft_id))
    return document


def load_verified_revision(db, draft_id):
    row = db.execute('''
        SELECT r.document FROM drafts AS d
        JOIN draft_revisions AS r ON r.draft_id = d.draft_id AND r.revision = d.current_revision
        WHERE d.draft_id = ?
    ''', (draft_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_draft', draft_id=draft_id)
    return json_value(row['document'])
