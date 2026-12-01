from copy import deepcopy

from tests.support import ClassroomTests, stroke


class PlotTests(ClassroomTests):
    def test_wrong_paper(self):
        room = self.room
        ticket = room.prepare([stroke('A')])
        room.mount('Q')
        self.reject(409, 'pickup_wrong_paper', room.pickup, ticket, 'Q')
        self.reject(404, 'plot_ticket_unclaimed', room.snapshot)
        altered = deepcopy(ticket)
        altered['release']['release_id'] = 'other-release'
        self.reject(409, 'pickup_payload_conflict', room.pickup, altered)
        self.reject(404, 'plot_ticket_unclaimed', room.snapshot)
        self.assertEqual(room.teacher('/sheets/Q')['state'], 'available')
        task = room.pickup(ticket)
        self.assertEqual(task['paper_id'], 'P')
        self.assertEqual(task['next_stroke_id'], 'A')
        self.assertEqual(task['release_id'], ticket['release']['release_id'])

    def test_in_flight_order(self):
        room = self.room
        task = room.pickup(room.prepare([stroke('A'), stroke('B', requires=['A'])]))
        task_id = task['task_id']
        self.reject(409, 'unexpected_stroke', room.begin, task_id, 'early', 'B')
        opened = room.begin(task_id, 't-a', 'A')
        self.assertEqual(opened['state'], 'in_flight')
        room.device.stage('t-a', 'inked')
        self.reject(409, 'stroke_in_flight', room.begin, task_id, 't-b', 'B')
        self.assertEqual(room.snapshot()['receipts'], [])
        room.stop_teacher()
        first = room.device.release('t-a')
        self.assertEqual(first['receipt']['position'], 1)
        opened_b = room.begin(task_id, 't-b', 'B')
        self.assertEqual(opened_b['stroke_id'], 'B')
        self.assertEqual(opened_b['state'], 'in_flight')
        self.assertEqual(room.plot(f'/tasks/{task_id}')['in_flight_attempt_id'], 't-b')
