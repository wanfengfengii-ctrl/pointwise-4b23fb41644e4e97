"""Final outcomes of the old attempt, reported late to either station."""
from plot.advance import frozen_stroke
from plot.handoff_journal import find_handoff, get_handoff, update_handoff
from plot.journal import get_attempt, get_task
from plot.receipts import append_first_receipt
from service import ApiError, json_value, request_json, transaction


def _outcome_value(outcome):
    if outcome not in ('inked', 'empty'):
        raise ApiError(400, 'invalid_outcome')
    return outcome


def _view(handoff):
    receipt = handoff['old_receipt']
    return {
        'attempt_id': handoff['old_attempt_id'], 'outcome': handoff['old_outcome'],
        'receipt': receipt['receipt_id'] if receipt is not None else None,
    }


def settle_source_outcome(db, handoff_id, attempt_id, outcome, teacher_url):
    outcome = _outcome_value(outcome)
    with transaction(db):
        handoff = get_handoff(db, handoff_id, 'source')
        if handoff['old_attempt_id'] != attempt_id:
            raise ApiError(409, 'handoff_attempt_conflict', attempt_id=attempt_id)
        if handoff['old_outcome'] is not None:
            if handoff['old_outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            return _view(handoff)
        attempt = get_attempt(db, attempt_id)
        if attempt is None:
            raise ApiError(404, 'unknown_attempt', attempt_id=attempt_id)
        if attempt['task_id'] != handoff['source_task_id']:
            raise ApiError(409, 'handoff_attempt_conflict', attempt_id=attempt_id)
        receipt = None
        if attempt['outcome'] is None:
            if outcome == 'inked':
                task = get_task(db, handoff['source_task_id'])
                position = task['ink_count'] + 1
                stroke = frozen_stroke(task, handoff['old_stroke_id'])
                receipt = append_first_receipt(db, task, attempt_id, stroke, position)
                db.execute('UPDATE plot_tasks SET ink_count = ? WHERE task_id = ?', (
                    position, handoff['source_task_id'],
                ))
            db.execute('UPDATE attempts SET outcome = ? WHERE attempt_id = ?', (outcome, attempt_id))
        else:
            if attempt['outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            if outcome == 'inked':
                row = db.execute(
                    'SELECT document FROM first_receipts WHERE attempt_id = ?', (attempt_id,),
                ).fetchone()
                receipt = json_value(row['document']) if row is not None else None
        update_handoff(db, handoff_id, 'source', old_outcome=outcome,
                       old_receipt=receipt, pending_outcome=None)
        handoff = get_handoff(db, handoff_id, 'source')
    request_json(teacher_url, '/internal/handoffs/old-outcome', data={
        'handoff_id': handoff_id, 'old_attempt_id': attempt_id, 'outcome': outcome,
        'receipt': receipt,
    })
    return _view(handoff)


def report_destination_outcome(db, handoff_id, attempt_id, outcome, teacher_url):
    outcome = _outcome_value(outcome)
    with transaction(db):
        handoff = get_handoff(db, handoff_id, 'destination')
        if handoff['old_attempt_id'] != attempt_id:
            raise ApiError(409, 'handoff_attempt_conflict', attempt_id=attempt_id)
        if handoff['old_outcome'] is not None:
            if handoff['old_outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            return _view(handoff)
    try:
        request_json(teacher_url, '/internal/handoffs/source-outcome', data={
            'handoff_id': handoff_id, 'attempt_id': attempt_id, 'outcome': outcome,
        })
    except ApiError as exc:
        if exc.status != 503:
            raise
        with transaction(db):
            current = get_handoff(db, handoff_id, 'destination')
            if current['old_outcome'] is not None:
                if current['old_outcome'] != outcome:
                    raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
                return _view(current)
            if current['pending_outcome'] is not None and current['pending_outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            update_handoff(db, handoff_id, 'destination', pending_outcome=outcome)
        raise ApiError(202, 'outcome_pending', attempt_id=attempt_id)
    return sync_destination_outcome(db, handoff_id, teacher_url)


def sync_destination_outcome(db, handoff_id, teacher_url):
    with transaction(db):
        handoff = get_handoff(db, handoff_id, 'destination')
        if handoff['old_outcome'] is not None:
            return _view(handoff)
    status = request_json(teacher_url, f'/internal/handoffs/{handoff_id}/status')
    outcome = status.get('old_outcome')
    if outcome is None:
        raise ApiError(202, 'outcome_pending', attempt_id=handoff['old_attempt_id'])
    with transaction(db):
        current = get_handoff(db, handoff_id, 'destination')
        if current['old_outcome'] is not None:
            return _view(current)
        receipt = status.get('old_receipt')
        update_handoff(db, handoff_id, 'destination', old_outcome=outcome,
                       old_receipt=receipt, pending_outcome=None)
        current = get_handoff(db, handoff_id, 'destination')
    return _view(current)


def flush_pending_outcomes(db, teacher_url):
    """Retry staged late reports after the teacher is reachable again."""
    rows = db.execute(
        "SELECT handoff_id, pending_outcome FROM handoffs WHERE role = 'destination' "
        "AND old_outcome IS NULL AND pending_outcome IS NOT NULL"
    ).fetchall()
    for row in rows:
        handoff = find_handoff(db, row['handoff_id'], 'destination', missing_ok=True)
        if handoff is None:
            continue
        try:
            request_json(teacher_url, '/internal/handoffs/source-outcome', data={
                'handoff_id': row['handoff_id'], 'attempt_id': handoff['old_attempt_id'],
                'outcome': row['pending_outcome'],
            })
        except ApiError as exc:
            if exc.status == 503:
                continue
            raise
        sync_destination_outcome(db, row['handoff_id'], teacher_url)
