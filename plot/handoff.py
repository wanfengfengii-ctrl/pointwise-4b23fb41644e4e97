"""Same-paper handoff workflows on the plotting stations.

The source station (甲台) opens a handoff once its single in-flight attempt is
detached and will never be resumed locally.  The destination station (乙台)
installs the portable credential, gets its own task for the same ticket and
paper, and may make one early pilot stroke while the old attempt is still
unverified.
"""
from uuid import uuid4

from plot.geometry import segments_intersect
from plot.handoff_journal import find_handoff, handoff_for_ticket, insert_handoff
from plot.journal import get_in_flight_attempt, get_task
from service import ApiError, json_text, json_value, request_json, transaction

CREDENTIAL_FIELDS = ('handoff_id', 'ticket_id', 'paper_id', 'release_id',
                     'source_task_id', 'old_attempt_id', 'old_stroke_id')


def _credential(document):
    if not isinstance(document, dict) or set(document) != set(CREDENTIAL_FIELDS):
        raise ApiError(400, 'invalid_handoff_payload')
    for field in CREDENTIAL_FIELDS:
        value = document[field]
        if not isinstance(value, str) or not value.strip() or '\x00' in value:
            raise ApiError(400, 'invalid_handoff_payload', field=field)
    return document


def read_handoff_payload(body):
    if not isinstance(body, dict):
        raise ApiError(400, 'invalid_handoff_payload')
    return _credential(body.get('handoff'))


def credential_document(record):
    return {field: record[field] for field in CREDENTIAL_FIELDS}


def _stroke_set(task):
    return {stroke['stroke_id']: stroke for stroke in task['ticket'].release['strokes']}


def _task_receipts(db, task_id):
    rows = db.execute(
        'SELECT document FROM first_receipts WHERE task_id = ? ORDER BY position', (task_id,),
    ).fetchall()
    return [json_value(row['document']) for row in rows]


def create_handoff(db, handoff_id, task_id, detach_id, teacher_url, self_url):
    with transaction(db):
        task = get_task(db, task_id)
        ticket = task['ticket']
        existing = handoff_for_ticket(db, ticket.ticket_id, 'source')
        in_flight = get_in_flight_attempt(db, task_id)
        if existing is not None:
            if (existing['handoff_id'] != handoff_id or existing['detach_id'] != detach_id
                    or existing['source_task_id'] != task_id
                    or in_flight is None
                    or existing['old_attempt_id'] != in_flight['attempt_id']):
                raise ApiError(409, 'handoff_parameters_conflict', handoff_id=handoff_id)
            return credential_document(existing)
        if in_flight is None:
            raise ApiError(409, 'handoff_requires_open_attempt', task_id=task_id)
        record = {
            'handoff_id': handoff_id, 'role': 'source', 'ticket_id': ticket.ticket_id,
            'paper_id': ticket.paper_id, 'detach_id': detach_id, 'source_task_id': task_id,
            'destination_task_id': None, 'old_attempt_id': in_flight['attempt_id'],
            'old_stroke_id': in_flight['stroke_id'], 'early_attempt_id': None,
            'old_outcome': None, 'old_receipt': None, 'pending_outcome': None,
        }
        record['release_id'] = ticket.release_id
        record['document'] = credential_document(record)
        request_json(teacher_url, '/internal/handoffs/register', data={
            'handoff_id': handoff_id, 'ticket_id': ticket.ticket_id, 'paper_id': ticket.paper_id,
            'release_id': ticket.release_id, 'source_task_id': task_id,
            'old_attempt_id': in_flight['attempt_id'], 'old_stroke_id': in_flight['stroke_id'],
            'station_url': self_url,
        })
        insert_handoff(db, record)
        return credential_document(record)


def install_handoff(db, credential, mounted_paper_id, teacher_url, self_url):
    credential = _credential(credential)
    with transaction(db):
        handoff_id = credential['handoff_id']
        existing = find_handoff(db, handoff_id, 'destination', missing_ok=True)
        if existing is not None:
            if credential_document(existing) != credential:
                raise ApiError(409, 'handoff_parameters_conflict', handoff_id=handoff_id)
            if existing['paper_id'] != mounted_paper_id:
                raise ApiError(409, 'handoff_wrong_paper', paper_id=mounted_paper_id)
            return {'handoff_id': handoff_id, 'task_id': existing['destination_task_id']}
        if mounted_paper_id != credential['paper_id']:
            raise ApiError(409, 'handoff_wrong_paper', paper_id=mounted_paper_id)
        if handoff_for_ticket(db, credential['ticket_id'], 'destination') is not None:
            raise ApiError(409, 'handoff_already_exists', handoff_id=handoff_id)
        registered = request_json(teacher_url, '/internal/handoffs/register', data={
            'handoff_id': handoff_id, 'ticket_id': credential['ticket_id'],
            'paper_id': credential['paper_id'], 'release_id': credential['release_id'],
            'source_task_id': credential['source_task_id'],
            'old_attempt_id': credential['old_attempt_id'], 'old_stroke_id': credential['old_stroke_id'],
            'station_url': self_url,
        })
        for field in ('ticket_id', 'paper_id', 'release_id', 'source_task_id',
                      'old_attempt_id', 'old_stroke_id'):
            if registered.get(field) != credential[field]:
                raise ApiError(409, 'handoff_parameters_conflict', handoff_id=handoff_id)
        ticket_payload = {
            'ticket_id': credential['ticket_id'],
            'paper': registered['paper'], 'release': registered['release'],
        }
        task_id = 'task-' + uuid4().hex
        db.execute(
            'INSERT INTO plot_tasks (task_id, ticket_id, paper_id, payload) VALUES (?, ?, ?, ?)',
            (task_id, credential['ticket_id'], mounted_paper_id, json_text(ticket_payload)),
        )
        record = {
            'handoff_id': handoff_id, 'role': 'destination', 'ticket_id': credential['ticket_id'],
            'paper_id': mounted_paper_id, 'detach_id': None,
            'source_task_id': credential['source_task_id'], 'destination_task_id': task_id,
            'old_attempt_id': credential['old_attempt_id'], 'old_stroke_id': credential['old_stroke_id'],
            'early_attempt_id': None, 'old_outcome': None, 'old_receipt': None,
            'pending_outcome': None, 'document': credential, 'release_id': credential['release_id'],
        }
        insert_handoff(db, record)
        request_json(teacher_url, '/internal/handoffs/install', data={
            'handoff_id': handoff_id, 'destination_task_id': task_id,
            'paper_id': credential['paper_id'], 'station_url': self_url,
        })
        return {'handoff_id': handoff_id, 'task_id': task_id}


def early_candidate(db, task, handoff):
    """The fixed-order stroke right after the old one, if it may be piloted."""
    order = task['ticket'].release['order']
    try:
        index = order.index(handoff['old_stroke_id'])
    except ValueError:
        return None
    if index + 1 >= len(order):
        return None
    strokes = _stroke_set(task)
    candidate = strokes[order[index + 1]]
    old = strokes[handoff['old_stroke_id']]
    inked = {receipt['stroke_id'] for receipt in _task_receipts(db, task['task_id'])}
    # Every prerequisite must really be inked already.  The pending old stroke
    # cannot count, so a stroke requiring it is never eligible.
    for required in candidate['requires']:
        if required == handoff['old_stroke_id'] or required not in inked:
            return None
        if strokes.get(required) is None:
            return None
    if segments_intersect((old['start'], old['end']), (candidate['start'], candidate['end'])):
        return None
    return candidate


def destination_next_stroke(db, task, handoff):
    order = task['ticket'].release['order']
    old_id = handoff['old_stroke_id']
    in_flight = get_in_flight_attempt(db, task['task_id'])
    if handoff['old_outcome'] is None:
        if in_flight is not None or handoff['early_attempt_id'] is not None:
            return None
        candidate = early_candidate(db, task, handoff)
        return candidate['stroke_id'] if candidate is not None else None
    if in_flight is not None:
        return None
    done = {receipt['stroke_id'] for receipt in _task_receipts(db, task['task_id'])}
    # An inked old stroke belongs to the source task, but it really is on the
    # paper and counts as finished for the destination's scheduling.
    if handoff['old_outcome'] == 'inked':
        done.add(old_id)
    elif old_id not in done:
        # An empty old stroke must be redone before anything that follows it.
        return old_id
    strokes = _stroke_set(task)
    for stroke_id in order:
        if stroke_id in done:
            continue
        if all(_prereq_done(required, strokes, handoff, done) for required in strokes[stroke_id]['requires']):
            return stroke_id
    return None


def _prereq_done(required, strokes, handoff, done):
    # The old stroke satisfies a prerequisite when it really is on the paper:
    # either it was inked at the source or an empty attempt was redrawn here.
    if required == handoff['old_stroke_id']:
        return handoff['old_outcome'] == 'inked' or required in done
    return required in done
