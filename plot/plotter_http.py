import argparse
from contextlib import closing
from pathlib import Path

from issue.payload import read_ticket_payload
from plot.advance import start_stroke
from plot.intake import accept_pickup, read_pickup_result
from plot.journal import ensure_plot_schema
from plot.outcomes import record_outcome
from plot.receipts import ensure_receipt_schema, read_ticket_receipts
from service import ApiError, JsonHandler, JsonServer, connect, identifier, request_json, run_server, transaction


def open_plot_database(path):
    db = connect(path)
    try:
        with transaction(db):
            ensure_plot_schema(db)
            ensure_receipt_schema(db)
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
                return start_stroke(db, identifier(body, 'task_id'), identifier(body, 'attempt_id'),
                                    identifier(body, 'stroke_id'))
            case 'POST', ('outcomes',):
                return record_outcome(db, identifier(body, 'attempt_id'), body.get('outcome'))
            case 'GET', ('tasks', task_id):
                return read_pickup_result(db, task_id)
            case 'GET', ('internal', 'tickets', ticket_id, 'receipts'):
                return read_ticket_receipts(db, ticket_id)
        raise ApiError(404, 'unknown_route')

    def _pickup(self, db, body):
        mounted_paper = identifier(body, 'paper_id')
        presented = read_ticket_payload(body.get('ticket'))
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
