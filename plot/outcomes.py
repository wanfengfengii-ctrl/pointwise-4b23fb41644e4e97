from plot.advance import attempt_result, frozen_stroke
from plot.journal import get_attempt, get_task
from plot.receipts import append_first_receipt
from service import ApiError, transaction


def record_outcome(db, attempt_id, outcome):
    if outcome not in ('inked', 'empty'):
        raise ApiError(400, 'invalid_outcome')
    with transaction(db):
        attempt = get_attempt(db, attempt_id)
        if attempt is None:
            raise ApiError(404, 'unknown_attempt', attempt_id=attempt_id)
        task_id = attempt['task_id']
        task = get_task(db, task_id)
        if attempt['outcome'] is not None:
            if attempt['outcome'] != outcome:
                raise ApiError(409, 'outcome_conflict', attempt_id=attempt_id)
            return attempt_result(db, task, attempt)
        if outcome == 'inked':
            position = task['ink_count'] + 1
            stroke = frozen_stroke(task, attempt['stroke_id'])
            append_first_receipt(db, task, attempt_id, stroke, position)
            db.execute('UPDATE plot_tasks SET ink_count = ? WHERE task_id = ?', (position, task_id))
        db.execute('UPDATE attempts SET outcome = ? WHERE attempt_id = ?', (outcome, attempt_id))
        return attempt_result(db, task, get_attempt(db, attempt_id))
