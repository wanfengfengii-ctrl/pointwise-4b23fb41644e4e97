"""Teacher-side view of the single same-paper handoff per ticket."""
from issue.freeze import get_release
from issue.tickets import get_ticket
from service import ApiError, json_text, json_value, path_id, request_json, transaction


def ensure_teacher_handoff_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS handoff_registry (
            handoff_id TEXT PRIMARY KEY,
            ticket_id TEXT NOT NULL UNIQUE,
            paper_id TEXT NOT NULL,
            release_id TEXT NOT NULL,
            source_task_id TEXT NOT NULL,
            destination_task_id TEXT,
            source_url TEXT,
            destination_url TEXT,
            old_attempt_id TEXT NOT NULL,
            old_stroke_id TEXT NOT NULL,
            old_outcome TEXT CHECK (old_outcome IN ('inked', 'empty')),
            old_receipt TEXT,
            document TEXT NOT NULL
        )
    ''')


def _decode(row):
    if row is None:
        return None
    value = json_value(row['document'])
    value.update({
        'destination_task_id': row['destination_task_id'], 'source_url': row['source_url'],
        'destination_url': row['destination_url'], 'old_outcome': row['old_outcome'],
        'old_receipt': json_value(row['old_receipt']) if row['old_receipt'] is not None else None,
        'old_attempt_id': row['old_attempt_id'], 'old_stroke_id': row['old_stroke_id'],
    })
    return value


def get_registry(db, handoff_id, *, missing_ok=False):
    row = db.execute('SELECT * FROM handoff_registry WHERE handoff_id = ?', (handoff_id,)).fetchone()
    if row is None and not missing_ok:
        raise ApiError(404, 'unknown_handoff', handoff_id=handoff_id)
    return _decode(row)


def registry_for_ticket(db, ticket_id):
    row = db.execute('SELECT * FROM handoff_registry WHERE ticket_id = ?', (ticket_id,)).fetchone()
    return _decode(row)


_REGISTER_FIELDS = ('handoff_id', 'ticket_id', 'paper_id', 'release_id', 'source_task_id',
                    'old_attempt_id', 'old_stroke_id')


def _station_url(body):
    url = body.get('station_url')
    if not isinstance(url, str) or not url.strip() or '\x00' in url or '://' not in url:
        raise ApiError(400, 'invalid_handoff_payload', field='station_url')
    return url


def register_handoff(db, body):
    for field in _REGISTER_FIELDS:
        if not isinstance(body.get(field), str) or not body[field].strip() or '\x00' in body[field]:
            raise ApiError(400, 'invalid_handoff_payload', field=field)
    station_url = _station_url(body)
    ticket = get_ticket(db, body['ticket_id'])
    if ticket.paper_id != body['paper_id'] or ticket.release_id != body['release_id']:
        raise ApiError(409, 'handoff_binding_conflict', handoff_id=body['handoff_id'])
    release = get_release(db, body['release_id'])
    if not any(stroke['stroke_id'] == body['old_stroke_id'] for stroke in release['strokes']):
        raise ApiError(404, 'unknown_stroke', stroke_id=body['old_stroke_id'])
    with transaction(db):
        existing = get_registry(db, body['handoff_id'], missing_ok=True)
        same_ticket = registry_for_ticket(db, body['ticket_id'])
        if existing is None and same_ticket is not None:
            raise ApiError(409, 'handoff_already_exists', handoff_id=same_ticket['handoff_id'])
        if existing is not None:
            for field in _REGISTER_FIELDS:
                if existing[field] != body[field]:
                    raise ApiError(409, 'handoff_parameters_conflict', handoff_id=body['handoff_id'])
            return {**_credential(existing), 'paper': ticket.paper, 'release': release}
        document = {field: body[field] for field in _REGISTER_FIELDS}
        db.execute('''
            INSERT INTO handoff_registry (
                handoff_id, ticket_id, paper_id, release_id, source_task_id, destination_task_id,
                source_url, destination_url, old_attempt_id, old_stroke_id, old_outcome,
                old_receipt, document
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?, NULL, NULL, ?)
        ''', (
            body['handoff_id'], body['ticket_id'], body['paper_id'], body['release_id'],
            body['source_task_id'], station_url, body['old_attempt_id'], body['old_stroke_id'],
            json_text(document),
        ))
        return {**document, 'paper': ticket.paper, 'release': release}


def _credential(record):
    return {field: record[field] for field in (
        'handoff_id', 'ticket_id', 'paper_id', 'release_id', 'source_task_id',
        'old_attempt_id', 'old_stroke_id',
    )}


def install_handoff(db, body):
    for field in ('handoff_id', 'destination_task_id', 'paper_id'):
        if not isinstance(body.get(field), str) or not body[field].strip() or '\x00' in body[field]:
            raise ApiError(400, 'invalid_handoff_payload', field=field)
    station_url = _station_url(body)
    with transaction(db):
        record = get_registry(db, body['handoff_id'])
        if record['paper_id'] != body['paper_id']:
            raise ApiError(409, 'handoff_wrong_paper', paper_id=body['paper_id'])
        if record['destination_task_id'] is not None:
            if record['destination_task_id'] != body['destination_task_id']:
                raise ApiError(409, 'handoff_parameters_conflict', handoff_id=body['handoff_id'])
        else:
            db.execute(
                'UPDATE handoff_registry SET destination_task_id = ?, destination_url = ? WHERE handoff_id = ?',
                (body['destination_task_id'], station_url, body['handoff_id']),
            )
        record = get_registry(db, body['handoff_id'])
        return _credential(record)


def record_old_outcome(db, body):
    handoff_id = body.get('handoff_id')
    attempt_id = body.get('old_attempt_id')
    outcome = body.get('outcome')
    if outcome not in ('inked', 'empty'):
        raise ApiError(400, 'invalid_outcome')
    with transaction(db):
        record = get_registry(db, handoff_id)
        if record['old_attempt_id'] != attempt_id:
            raise ApiError(409, 'handoff_attempt_conflict', attempt_id=attempt_id)
        if record['old_outcome'] is not None:
            if record['old_outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            return {'handoff_id': handoff_id, 'old_outcome': outcome,
                    'old_receipt': record['old_receipt']}
        receipt = body.get('receipt')
        if receipt is not None:
            if not isinstance(receipt, dict) or receipt.get('attempt_id') != attempt_id:
                raise ApiError(400, 'invalid_receipt')
        db.execute(
            'UPDATE handoff_registry SET old_outcome = ?, old_receipt = ? WHERE handoff_id = ?',
            (outcome, json_text(receipt) if receipt is not None else None, handoff_id),
        )
        record = get_registry(db, handoff_id)
        return {'handoff_id': handoff_id, 'old_outcome': outcome, 'old_receipt': record['old_receipt']}


def forward_old_outcome(db, body):
    """Ask the source station to settle the late old-attempt report."""
    handoff_id = body.get('handoff_id')
    if not isinstance(handoff_id, str) or not handoff_id.strip():
        raise ApiError(400, 'invalid_identifier', field='handoff_id')
    outcome = body.get('outcome')
    if outcome not in ('inked', 'empty'):
        raise ApiError(400, 'invalid_outcome')
    record = get_registry(db, handoff_id)
    if record['old_attempt_id'] != body.get('attempt_id'):
        raise ApiError(409, 'handoff_attempt_conflict', attempt_id=body.get('attempt_id'))
    if record['old_outcome'] is not None:
        if record['old_outcome'] != outcome:
            raise ApiError(409, 'outcome_conflict', attempt_id=body.get('attempt_id'))
        return {'handoff_id': handoff_id, 'old_outcome': record['old_outcome'],
                'old_receipt': record['old_receipt']}
    if not record['source_url']:
        raise ApiError(503, 'peer_unavailable')
    try:
        return request_json(record['source_url'],
                            f'/internal/handoffs/{path_id(handoff_id)}/settle',
                            data={'attempt_id': body['attempt_id'], 'outcome': outcome})
    except ApiError as exc:
        if exc.status == 503:
            raise
        raise


def handoff_status(db, handoff_id):
    record = get_registry(db, handoff_id)
    return {
        'handoff_id': handoff_id, 'old_outcome': record['old_outcome'],
        'old_receipt': record['old_receipt'],
        'destination_task_id': record['destination_task_id'],
    }
