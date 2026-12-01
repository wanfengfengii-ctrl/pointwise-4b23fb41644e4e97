from plot.journal import get_attempt, get_in_flight_attempt, get_task
from plot.receipts import get_first_receipt
from service import ApiError, transaction


def get_next_stroke(task):
    order = task['ticket'].release['order']
    index = task['ink_count']
    return order[index] if index < len(order) else None


def frozen_stroke(task, stroke_id):
    return next(stroke for stroke in task['ticket'].release['strokes'] if stroke['stroke_id'] == stroke_id)


def attempt_result(db, task, attempt):
    stroke_id = attempt['stroke_id']
    outcome = attempt['outcome']
    result = {'attempt_id': attempt['attempt_id'], 'task_id': attempt['task_id'], 'stroke_id': stroke_id}
    if outcome is None:
        return {**result, 'state': 'in_flight', 'stroke': frozen_stroke(task, stroke_id)}
    receipt = get_first_receipt(db, task['task_id'], stroke_id) if outcome == 'inked' else None
    return {**result, 'state': 'settled', 'outcome': outcome, 'receipt': receipt}


def start_stroke(db, task_id, attempt_id, stroke_id):
    with transaction(db):
        previous = get_attempt(db, attempt_id)
        if previous is not None and (previous['task_id'], previous['stroke_id']) != (task_id, stroke_id):
            raise ApiError(409, 'attempt_parameters_conflict', attempt_id=attempt_id)
        task = get_task(db, task_id)
        if previous is not None:
            return attempt_result(db, task, previous)
        in_flight = get_in_flight_attempt(db, task_id)
        if in_flight is not None:
            raise ApiError(409, 'stroke_in_flight', attempt_id=in_flight['attempt_id'])
        expected = get_next_stroke(task)
        if stroke_id != expected:
            raise ApiError(409, 'unexpected_stroke', next_stroke_id=expected)
        db.execute('INSERT INTO attempts (attempt_id, task_id, stroke_id) VALUES (?, ?, ?)', (
            attempt_id, task_id, stroke_id,
        ))
        return attempt_result(db, task, get_attempt(db, attempt_id))
