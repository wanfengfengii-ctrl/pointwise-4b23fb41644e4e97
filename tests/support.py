import json
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from issue.teacher_http import make_teacher_server
from plot.device import DeviceFixture
from plot.plotter_http import make_plot_server
from service import ApiError, path_id, request_json


def stroke(stroke_id, *, requires=(), color='black', start=(1, 1), end=(4, 1)):
    return {'stroke_id': stroke_id, 'start': list(start), 'end': list(end),
            'color': color, 'requires': list(requires)}


class Classroom:
    def __enter__(self):
        self.stack = ExitStack()
        try:
            self.directory = Path(self.stack.enter_context(TemporaryDirectory(prefix='classroom-')))
            self.teacher_db = self.directory / 'teacher.sqlite3'
            self.plot_db = self.directory / 'plot.sqlite3'
            self.teacher_server = None
            self.plot_server = None
            self.stack.callback(self.stop_teacher)
            self.stack.callback(self.stop_plot)
            self.start_teacher()
            self.start_plot()
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *error):
        return self.stack.__exit__(*error)

    def _launch(self, server):
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        return thread

    def start_teacher(self, session='evening'):
        peer = self.plot_server.base_url if self.plot_server is not None else ''
        self.teacher_server = make_teacher_server(self.teacher_db, 0, peer, session)
        if self.plot_server is not None:
            self.plot_server.peer_url = self.teacher_server.base_url
        self.teacher_thread = self._launch(self.teacher_server)

    def start_plot(self):
        peer = self.teacher_server.base_url if self.teacher_server is not None else ''
        self.plot_server = make_plot_server(self.plot_db, 0, peer)
        if self.teacher_server is not None:
            self.teacher_server.peer_url = self.plot_server.base_url
        self.plot_thread = self._launch(self.plot_server)
        self.device = DeviceFixture(self.plot_server.base_url)

    @staticmethod
    def _stop(server, thread):
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError('classroom service did not stop')

    def stop_teacher(self):
        if self.teacher_server is not None:
            self._stop(self.teacher_server, self.teacher_thread)
            self.teacher_server = None

    def stop_plot(self):
        if self.plot_server is not None:
            self._stop(self.plot_server, self.plot_thread)
            self.plot_server = None

    def teacher(self, path, data=None):
        return request_json(self.teacher_server.base_url, path, data=data)

    def plot(self, path, data=None):
        return request_json(self.plot_server.base_url, path, data=data)

    def mount(self, paper_id='P', width=10, height=8, orientation='landscape'):
        return self.teacher('/sheets', {'paper_id': paper_id, 'width': width, 'height': height,
                                        'orientation': orientation})

    def preview(self, strokes, paper_id='P'):
        return self.teacher('/previews', {'paper_id': paper_id, 'strokes': strokes})

    def freeze(self, draft_id):
        return self.teacher('/releases', {'draft_id': draft_id})

    def ticket(self, release_id, paper_id='P', ticket_id='T'):
        return self.teacher('/tickets', {'ticket_id': ticket_id, 'paper_id': paper_id, 'release_id': release_id})

    def pickup(self, ticket, paper_id='P'):
        return self.plot('/pickups', {'ticket': ticket, 'paper_id': paper_id})

    def prepare(self, strokes):
        self.mount()
        draft = self.preview(strokes)
        release = self.freeze(draft['draft_id'])
        return self.ticket(release['release_id'])

    def begin(self, task_id, attempt_id, stroke_id):
        return self.plot('/strokes', {'task_id': task_id, 'attempt_id': attempt_id, 'stroke_id': stroke_id})

    def finish(self, attempt_id, outcome='inked'):
        self.device.stage(attempt_id, outcome)
        return self.device.release(attempt_id)

    def draw(self, task_id, attempt_id, stroke_id, outcome='inked'):
        self.begin(task_id, attempt_id, stroke_id)
        return self.finish(attempt_id, outcome)

    def snapshot(self, ticket_id='T'):
        return self.plot(f'/internal/tickets/{path_id(ticket_id)}/receipts')

    def seal(self, delivery_id='D', ticket_id='T'):
        return self.teacher('/deliveries', {'delivery_id': delivery_id, 'ticket_id': ticket_id})

    def discard_outcome_body(self, attempt_id, outcome):
        origin = urlsplit(self.plot_server.base_url)
        connection = HTTPConnection(origin.hostname, origin.port, timeout=5)
        try:
            connection.request('POST', '/outcomes', json.dumps({'attempt_id': attempt_id, 'outcome': outcome}),
                               headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            status = response.status
            response.close()
            return status
        finally:
            connection.close()


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        self.room = self.enterContext(Classroom())

    def reject(self, status, label, call, *args, **kwargs):
        with self.assertRaises(ApiError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.status, status)
        self.assertEqual(caught.exception.response['error'], label)
        return caught.exception.response


def _check(actual, expected, label):
    if actual != expected:
        raise AssertionError(f'{label}: expected {expected!r}, got {actual!r}')


def _scenario(case_id, source, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    _check(actual, expected, case_id)
    _check(downstream_actual, downstream_expected, case_id + ' downstream')
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': source, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, separators=(',', ':')))


def demo():
    path = Path(__file__).resolve().parents[1] / 'samples' / 'classroom.json'
    sample = json.loads(path.read_text(encoding='utf-8'))
    paper_id = sample['paper']['paper_id']
    expected_order = sample['expected_order']
    empty_stroke = sample['empty_first_attempt_for']
    with Classroom() as room:
        room.teacher('/sheets', sample['paper'])
        preview = room.preview(sample['strokes'], paper_id)
        release = room.freeze(preview['draft_id'])
        ticket = room.ticket(release['release_id'], paper_id)
        task = room.pickup(ticket, paper_id)
        _scenario('N1', sample['strokes'], expected_order, preview['order'],
                  {'order': expected_order, 'first': 'A'},
                  {'order': ticket['release']['order'], 'first': task['next_stroke_id']},
                  ['draft/dependencies.py', 'draft/preview.py', 'issue/freeze.py', 'plot/advance.py'],
                  'A 和 C 起初可选。A 解锁 B 后，C 的登记位置仍早于 B。')
        task_id = task['task_id']
        first = room.draw(task_id, 'demo-a', 'A')['receipt']
        second = room.draw(task_id, 'demo-c', 'C')['receipt']
        _check(first['start'], second['start'], 'coincident starts')
        _check(first['end'], second['end'], 'coincident ends')
        if first['receipt_id'] == second['receipt_id']:
            raise AssertionError('two original strokes share a receipt ID')
        room.begin(task_id, 'demo-empty', empty_stroke)
        room.device.stage('demo-empty', 'empty')
        _check(room.plot(f'/tasks/{task_id}')['in_flight_attempt_id'], 'demo-empty', 'held outcome')
        empty = room.device.release('demo-empty')
        try:
            room.seal()
        except ApiError as exc:
            missing = {'status': exc.status, **exc.response}
        else:
            raise AssertionError('partial paper was accepted')
        room.draw(task_id, 'demo-retry', 'B')
        delivery = room.seal()
        readback = room.teacher(f'/sheets/{path_id(paper_id)}/delivery')
        _check(readback, delivery, 'fixed delivery readback')
        _check(readback['release_id'], release['release_id'], 'fixed release')
        _check(readback['receipts'][:2], [first, second], 'original first receipts')
        _scenario('N6', {'attempted': ['A', 'C', 'B', 'B'], 'first_B_outcome': 'empty'},
                  {'outcome': 'empty', 'receipt': None, 'missing': {'status': 409, 'error': 'missing_strokes', 'missing': ['B']}},
                  {'outcome': empty['outcome'], 'receipt': empty['receipt'], 'missing': missing},
                  {'order': ['A', 'C', 'B'], 'positions': [1, 2, 3]},
                  {'order': [row['stroke_id'] for row in readback['receipts']],
                   'positions': [row['position'] for row in readback['receipts']]},
                  ['plot/outcomes.py', 'plot/receipts.py', 'delivery/coverage.py', 'delivery/seal.py', 'delivery/lookup.py'],
                  'A、C、补画的 B 三次实际落墨依次占位置 1、2、3。第一次 B 空走，故当时只缺 B。')
    return 0


if __name__ == '__main__':
    raise SystemExit(demo())
