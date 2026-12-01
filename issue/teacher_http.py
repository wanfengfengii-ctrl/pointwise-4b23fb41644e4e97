import argparse
import sys
from contextlib import closing
from pathlib import Path

from delivery.lookup import read_delivery_by_id, read_delivery_by_paper
from delivery.seal import ensure_delivery_schema, seal_delivery
from draft.preview import create_preview, revise_preview
from draft.revisions import ensure_draft_schema, load_verified_revision
from issue.freeze import ensure_release_schema, freeze_draft, get_release
from issue.payload import read_ticket_payload
from issue.pickup import confirm_pickup, ensure_pickup_schema, get_pickup_payload
from issue.tickets import ensure_ticket_schema, get_ticket, issue_ticket
from service import ApiError, JsonHandler, JsonServer, connect, identifier, json_text, json_value, run_server, transaction
from sheet.catalog import ensure_paper_schema, get_paper
from sheet.mount import mount_paper


def open_teacher_database(path):
    db = connect(path)
    try:
        with transaction(db):
            ensure_paper_schema(db)
            ensure_draft_schema(db)
            ensure_release_schema(db)
            ensure_ticket_schema(db)
            ensure_pickup_schema(db)
            ensure_delivery_schema(db)
    except Exception:
        db.close()
        raise
    return db


class TeacherHandler(JsonHandler):
    def dispatch(self, db, method, path, body):
        if method == 'GET':
            return self._lookup(db, path)
        match path:
            case ('sheets',):
                return mount_paper(db, identifier(body, 'paper_id'), body.get('width'), body.get('height'),
                                   body.get('orientation'), self.server.session_id)
            case ('previews',):
                return create_preview(db, identifier(body, 'paper_id'), body.get('strokes'))
            case ('releases',):
                return freeze_draft(db, identifier(body, 'draft_id'))
            case ('tickets',):
                payload = issue_ticket(db, identifier(body, 'ticket_id'), identifier(body, 'paper_id'),
                                       identifier(body, 'release_id'))
                return payload.as_json()
            case ('deliveries',):
                return seal_delivery(db, identifier(body, 'delivery_id'), identifier(body, 'ticket_id'),
                                     self.server.peer_url)
            case ('internal', 'pickup-payload'):
                return get_pickup_payload(db, read_ticket_payload(body.get('ticket'))).as_json()
            case ('internal', 'pickup-confirm'):
                return confirm_pickup(db, identifier(body, 'ticket_id'), identifier(body, 'task_id'),
                                      identifier(body, 'paper_id'), identifier(body, 'release_id'))
        raise ApiError(404, 'unknown_route')

    def _lookup(self, db, path):
        match path:
            case ('sheets', paper_id, 'delivery'):
                return read_delivery_by_paper(db, paper_id)
            case ('sheets', paper_id):
                return get_paper(db, paper_id)
            case ('previews', draft_id):
                return load_verified_revision(db, draft_id)
            case ('releases', release_id):
                return get_release(db, release_id)
            case ('tickets', ticket_id):
                return get_ticket(db, ticket_id).as_json()
            case ('deliveries', delivery_id):
                return read_delivery_by_id(db, delivery_id)
        raise ApiError(404, 'unknown_route')


def make_teacher_server(db_path, port, plot_url, session_id='classroom', *, verbose=False):
    identifier({'session_id': session_id}, 'session_id')
    with closing(open_teacher_database(db_path)):
        server = JsonServer(port, TeacherHandler, db_path, plot_url, session_id=session_id)
    server.verbose = verbose
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='Classroom teacher service')
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve')
    serve.add_argument('--db', required=True, type=Path)
    serve.add_argument('--port', type=int, default=8040)
    serve.add_argument('--plot-url', default='http://127.0.0.1:8041')
    serve.add_argument('--session', default='classroom')
    revise = commands.add_parser('revise')
    revise.add_argument('--db', required=True, type=Path)
    revise.add_argument('--draft-id', required=True)
    revise.add_argument('--input', required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == 'serve':
        return run_server(make_teacher_server(args.db, args.port, args.plot_url, args.session, verbose=True))
    try:
        document = json_value(args.input.read_text(encoding='utf-8'))
        if not isinstance(document, dict):
            raise ApiError(400, 'expected_object')
        with closing(open_teacher_database(args.db)) as db:
            revision = revise_preview(db, args.draft_id, document.get('strokes'))
    except ApiError as exc:
        print(json_text({'status': exc.status, **exc.response}), file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json_text(revision))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
