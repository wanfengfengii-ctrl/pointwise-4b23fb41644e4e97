import json
import sqlite3
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen


class ApiError(Exception):
    def __init__(self, status, error, **details):
        super().__init__(error)
        self.status = status
        self.response = {'error': error, **details}


def json_text(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def json_value(text):
    def reject_constant(value):
        raise ValueError(value)

    return json.loads(text, parse_constant=reject_constant)


def identifier(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ApiError(400, 'invalid_identifier', field=field)
    return value


def path_id(value):
    return quote(value, safe='')


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def transaction(db, *, write=True):
    with db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield


def request_json(base_url, path, *, data=None):
    headers = {'Accept': 'application/json'}
    raw = None
    if data is not None:
        headers['Content-Type'] = 'application/json'
        raw = json_text(data).encode('utf-8')
    request = Request(base_url.rstrip('/') + path, data=raw, headers=headers)
    try:
        with urlopen(request, timeout=5) as response:
            value = json_value(response.read())
    except HTTPError as exc:
        with exc:
            try:
                error = json_value(exc.read())
                if not isinstance(error, dict) or not isinstance(error.get('error'), str):
                    raise ValueError('invalid error response')
                label = error.pop('error')
            except (ValueError, OSError) as invalid:
                raise ApiError(502, 'invalid_peer_response') from invalid
        raise ApiError(exc.code, label, **error) from exc
    except (URLError, OSError) as exc:
        raise ApiError(503, 'peer_unavailable') from exc
    except ValueError as exc:
        raise ApiError(502, 'invalid_peer_response') from exc
    if not isinstance(value, dict):
        raise ApiError(502, 'invalid_peer_response')
    return value


class JsonServer(ThreadingHTTPServer):
    def __init__(self, port, handler, db_path, peer_url, *, session_id=None):
        self.db_path = db_path
        self.peer_url = peer_url
        self.session_id = session_id
        super().__init__(('127.0.0.1', port), handler)

    @property
    def base_url(self):
        return f'http://127.0.0.1:{self.server_port}'


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._run('GET')

    def do_POST(self):
        self._run('POST')

    def _read_body(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0:
                raise ValueError('empty body')
            body = json_value(self.rfile.read(size))
        except ValueError as exc:
            raise ApiError(400, 'invalid_json') from exc
        if not isinstance(body, dict):
            raise ApiError(400, 'expected_object')
        return body

    def _run(self, method):
        try:
            path = tuple(unquote(part) for part in urlsplit(self.path).path.split('/') if part)
            body = self._read_body() if method == 'POST' else None
            with closing(connect(self.server.db_path)) as db:
                result = self.dispatch(db, method, path, body)
            status = 200
        except ApiError as exc:
            result, status = exc.response, exc.status
        payload = json_text(result).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        if self.server.verbose:
            super().log_message(fmt, *args)


def run_server(server):
    with server:
        print(server.base_url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
