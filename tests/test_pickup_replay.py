from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy

from issue.payload import read_ticket_payload
from issue.pickup import confirmed_task
from plot.intake import accept_pickup
from service import ApiError, connect
from tests.support import ClassroomTests, stroke


class PickupReplayTests(ClassroomTests):
    def test_exclusive_ticket(self):
        room = self.room
        ticket = room.prepare([stroke('A')])
        release_id = ticket['release']['release_id']
        room.mount('Q', width=9)
        self.reject(409, 'ticket_paper_specification_conflict', room.ticket, release_id, 'Q', 'wrong-width')
        self.reject(409, 'paper_occupied', room.ticket, release_id, 'P', 'another-ticket')
        self.assertEqual(room.ticket(release_id), ticket)
        self.assertEqual(room.teacher('/sheets/P')['ticket_id'], 'T')
        self.assertEqual(room.teacher('/sheets/Q')['state'], 'available')

    def test_pickup_replay(self):
        room = self.room
        ticket = room.prepare([stroke('A'), stroke('B')])
        task_id = room.pickup(ticket)['task_id']
        room.draw(task_id, 't-a', 'A')
        replay = room.pickup(ticket)
        self.assertEqual(replay['task_id'], task_id)
        self.assertEqual(replay['next_stroke_id'], 'B')
        with closing(connect(room.teacher_db)) as db:
            self.assertEqual(confirmed_task(db, 'T'), task_id)
        altered = deepcopy(ticket)
        altered['release']['strokes'][0]['color'] = 'red'
        self.reject(409, 'pickup_payload_conflict', room.pickup, altered)
        self.assertEqual(room.snapshot()['receipts'][0]['color'], 'black')

    def test_confirmation_can_resume_after_local_commit(self):
        room = self.room
        ticket = room.prepare([stroke('A')])
        verified = room.teacher('/internal/pickup-payload', {'ticket': ticket})
        # Commit the exact intake step, then stop before the separate confirmation step.
        with closing(connect(room.plot_db)) as db:
            task_id = accept_pickup(db, read_ticket_payload(verified), 'P')
        with closing(connect(room.teacher_db)) as db:
            self.assertIsNone(confirmed_task(db, 'T'))
        room.stop_plot()
        room.start_plot()
        self.assertEqual(room.pickup(ticket)['task_id'], task_id)
        with closing(connect(room.teacher_db)) as db:
            self.assertEqual(confirmed_task(db, 'T'), task_id)
        receipt = room.draw(task_id, 't-a', 'A')['receipt']
        self.assertEqual(room.seal()['receipts'], [receipt])

    def test_same_stroke_busy(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('A'), stroke('B')]))['task_id']
        opened = room.begin(task_id, 't1', 'A')
        room.device.stage('t1', 'empty')
        self.assertEqual(room.begin(task_id, 't1', 'A'), opened)
        self.reject(409, 'attempt_parameters_conflict', room.begin, task_id, 't1', 'B')
        self.reject(409, 'stroke_in_flight', room.begin, task_id, 't2', 'A')
        self.assertEqual(room.plot(f'/tasks/{task_id}')['in_flight_attempt_id'], 't1')
        room.device.release('t1')
        self.assertEqual(room.draw(task_id, 't2', 'A')['receipt']['position'], 1)

    def test_concurrent_starts_have_one_winner(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('A')]))['task_id']

        def start(attempt_id):
            try:
                room.begin(task_id, attempt_id, 'A')
                return 200, attempt_id
            except ApiError as exc:
                return exc.status, exc.response['attempt_id']

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start, ['race-one', 'race-two']))
        winner, rejected = sorted(results)
        self.assertEqual(winner[0], 200)
        self.assertEqual(rejected, (409, winner[1]))
        self.assertEqual(room.plot(f'/tasks/{task_id}')['in_flight_attempt_id'], winner[1])
        self.assertEqual(room.finish(winner[1])['receipt']['position'], 1)
