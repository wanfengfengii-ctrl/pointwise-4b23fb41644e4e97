import argparse
from contextlib import closing
from pathlib import Path

from issue.payload import read_ticket_payload
from plot.advance import attempt_result, start_stroke
from plot.handoff import (
    create_handoff, destination_next_stroke, early_candidate,
    install_handoff, read_handoff_payload,
)
from plot.handoff_journal import ensure_handoff_schema, find_handoff, get_handoff, handoff_for_ticket, update_handoff
from plot.handoff_outcomes import (
    flush_pending_outcomes, report_destination_outcome, settle_source_outcome,
    sync_destination_outcome,
)
from plot.intake import accept_pickup, read_pickup_result
from plot.journal import ensure_plot_schema, get_attempt, get_in_flight_attempt, get_task
from plot.outcomes import record_outcome
from plot.receipts import ensure_receipt_schema, read_ticket_receipts
from service import ApiError, JsonHandler, JsonServer, connect, identifier, json_value, request_json, run_server, transaction


def open_plot_database(path):
    db = connect(path)
    try:
        with transaction(db):
            ensure_plot_schema(db)
            ensure_receipt_schema(db)
            ensure_handoff_schema(db)
    except Exception:
        db.close()
        raise
    return db


class PlotterHandler(JsonHandler):
    def dispatch(self, db, method, path, body):
        match method, path:
            case 'POST', ('pickups',):
                return self._pickup(db, body)
            case 'POST', ('strokes',):
                return self._start_stroke(db, body)
            case 'POST', ('outcomes',):
                return self._outcome(db, body)
            case 'POST', ('handoffs',):
                return create_handoff(db, identifier(body, 'handoff_id'),
                                      identifier(body, 'task_id'), identifier(body, 'detach_id'),
                                      self.server.peer_url, self.server.base_url)
            case 'POST', ('handoffs', 'install'):
                return install_handoff(db, read_handoff_payload(body),
                                       identifier(body, 'paper_id'), self.server.peer_url,
                                       self.server.base_url)
            case 'POST', ('handoffs', handoff_id, 'outcomes'):
                return self._handoff_outcome(db, handoff_id, body)
            case 'GET', ('handoffs', handoff_id):
                return self._read_handoff(db, handoff_id)
            case 'GET', ('tasks', task_id):
                return read_pickup_result(db, task_id)
            case 'GET', ('internal', 'tickets', ticket_id, 'receipts'):
                return read_ticket_receipts(db, ticket_id)
            case 'POST', ('internal', 'handoffs', handoff_id, 'settle'):
                return settle_source_outcome(db, handoff_id, identifier(body, 'attempt_id'),
                                             body.get('outcome'), self.server.peer_url)
        raise ApiError(404, 'unknown_route')

    def _start_stroke(self, db, body):
        task_id = identifier(body, 'task_id')
        attempt_id = identifier(body, 'attempt_id')
        stroke_id = identifier(body, 'stroke_id')
        ticket_id = get_task(db, task_id)['ticket'].ticket_id
        handoff = handoff_for_ticket(db, ticket_id, 'destination')
        if handoff is not None:
            return self._start_destination_stroke(db, handoff, task_id, attempt_id, stroke_id)
        source = handoff_for_ticket(db, ticket_id, 'source')
        if source is not None:
            raise ApiError(409, 'handoff_pen_closed', task_id=task_id)
        return start_stroke(db, task_id, attempt_id, stroke_id)

    def _start_destination_stroke(self, db, handoff, task_id, attempt_id, stroke_id):
        # Pull any finalized old outcome from the teacher before scheduling, so
        # a report settled on the source station is observed even without a
        # prior GET.  Pending/offline states simply leave the local view as-is.
        if handoff['old_outcome'] is None:
            try:
                sync_destination_outcome(db, handoff['handoff_id'], self.server.peer_url)
            except ApiError as exc:
                if exc.status not in (202, 503):
                    raise
        with transaction(db):
            previous = get_attempt(db, attempt_id)
            if previous is not None and (previous['task_id'], previous['stroke_id']) != (task_id, stroke_id):
                raise ApiError(409, 'attempt_parameters_conflict', attempt_id=attempt_id)
            task = get_task(db, task_id)
            if previous is not None:
                return attempt_result(db, task, previous)
            current = get_handoff(db, handoff['handoff_id'], 'destination')
            in_flight = get_in_flight_attempt(db, task_id)
            if in_flight is not None:
                raise ApiError(409, 'stroke_in_flight', attempt_id=in_flight['attempt_id'])
            expected = destination_next_stroke(db, task, current)
            if stroke_id != expected:
                raise ApiError(409, 'unexpected_stroke', next_stroke_id=expected)
            if current['old_outcome'] is None:
                candidate = early_candidate(db, task, current)
                if candidate is None or candidate['stroke_id'] != stroke_id or current['early_attempt_id'] is not None:
                    raise ApiError(409, 'early_attempt_not_allowed', stroke_id=stroke_id)
            db.execute('INSERT INTO attempts (attempt_id, task_id, stroke_id) VALUES (?, ?, ?)', (
                attempt_id, task_id, stroke_id,
            ))
            if current['old_outcome'] is None:
                update_handoff(db, current['handoff_id'], 'destination', early_attempt_id=attempt_id)
            return attempt_result(db, task, get_attempt(db, attempt_id))

    def _outcome(self, db, body):
        attempt_id = identifier(body, 'attempt_id')
        with transaction(db, write=False):
            attempt = get_attempt(db, attempt_id)
            if attempt is None:
                raise ApiError(404, 'unknown_attempt', attempt_id=attempt_id)
            task = get_task(db, attempt['task_id'])
            ticket_id = task['ticket'].ticket_id
            source = handoff_for_ticket(db, ticket_id, 'source')
        if source is not None and attempt_id == source['old_attempt_id']:
            return settle_source_outcome(db, source['handoff_id'], attempt_id,
                                         body.get('outcome'), self.server.peer_url)
        return record_outcome(db, attempt_id, body.get('outcome'))

    def _handoff_outcome(self, db, handoff_id, body):
        attempt_id = identifier(body, 'attempt_id')
        source = find_handoff(db, handoff_id, 'source', missing_ok=True)
        if source is not None:
            return settle_source_outcome(db, handoff_id, attempt_id, body.get('outcome'),
                                         self.server.peer_url)
        destination = find_handoff(db, handoff_id, 'destination', missing_ok=True)
        if destination is not None:
            return report_destination_outcome(db, handoff_id, attempt_id, body.get('outcome'),
                                              self.server.peer_url)
        raise ApiError(404, 'unknown_handoff', handoff_id=handoff_id)

    def _read_handoff(self, db, handoff_id):
        source = find_handoff(db, handoff_id, 'source', missing_ok=True)
        destination = find_handoff(db, handoff_id, 'destination', missing_ok=True)
        record = destination if destination is not None else source
        if record is None:
            raise ApiError(404, 'unknown_handoff', handoff_id=handoff_id)
        role = 'destination' if destination is not None else 'source'
        if role == 'destination':
            flush_pending_outcomes(db, self.server.peer_url)
            current = get_handoff(db, handoff_id, role)
            if current['old_outcome'] is None:
                try:
                    sync_destination_outcome(db, handoff_id, self.server.peer_url)
                except ApiError as exc:
                    if exc.status not in (202, 503):
                        raise
        with transaction(db, write=False):
            current = get_handoff(db, handoff_id, role)
            early_receipt = None
            if current['early_attempt_id'] is not None:
                row = db.execute(
                    'SELECT document FROM first_receipts WHERE attempt_id = ?',
                    (current['early_attempt_id'],),
                ).fetchone()
                if row is not None:
                    early_receipt = json_value(row['document'])['receipt_id']
            next_stroke_id = None
            if role == 'destination':
                task = get_task(db, current['destination_task_id'])
                next_stroke_id = destination_next_stroke(db, task, current)
        return {
            'handoff_id': handoff_id, 'ticket_id': current['ticket_id'],
            'old_attempt_id': current['old_attempt_id'], 'old_outcome': current['old_outcome'],
            'early_receipt': early_receipt, 'next_stroke_id': next_stroke_id,
        }

    def _pickup(self, db, body):
        mounted_paper = identifier(body, 'paper_id')
        presented = read_ticket_payload(body.get('ticket'))
        if handoff_for_ticket(db, presented.ticket_id, 'source') is not None or \
                handoff_for_ticket(db, presented.ticket_id, 'destination') is not None:
            raise ApiError(409, 'ticket_handoff_only', ticket_id=presented.ticket_id)
        signed = request_json(self.server.peer_url, '/internal/pickup-payload', data={'ticket': presented.as_json()})
        ticket = read_ticket_payload(signed)
        task_id = accept_pickup(db, ticket, mounted_paper)
        request_json(self.server.peer_url, '/internal/pickup-confirm', data={
            'ticket_id': ticket.ticket_id, 'task_id': task_id,
            'paper_id': ticket.paper_id, 'release_id': ticket.release_id,
        })
        return read_pickup_result(db, task_id)


def make_plot_server(db_path, port, teacher_url, *, verbose=False):
    with closing(open_plot_database(db_path)):
        server = JsonServer(port, PlotterHandler, db_path, teacher_url)
    server.verbose = verbose
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='Classroom plotter service')
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve')
    serve.add_argument('--db', required=True, type=Path)
    serve.add_argument('--port', type=int, default=8041)
    serve.add_argument('--teacher-url', default='http://127.0.0.1:8040')
    args = parser.parse_args(argv)
    return run_server(make_plot_server(args.db, args.port, args.teacher_url, verbose=True))


if __name__ == '__main__':
    raise SystemExit(main())
