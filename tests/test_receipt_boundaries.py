import io
import json
from contextlib import redirect_stdout

from issue.teacher_http import main as teacher_main
from tests.support import ClassroomTests, stroke


class ReceiptBoundaryTests(ClassroomTests):
    def test_empty_attempt_replay(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('A')]))['task_id']
        empty = room.draw(task_id, 'empty-a', 'A', 'empty')
        room.begin(task_id, 'ink-a', 'A')
        self.assertEqual(room.finish('empty-a', 'empty'), empty)
        self.assertEqual(room.begin(task_id, 'empty-a', 'A'), empty)
        self.assertEqual(room.plot(f'/tasks/{task_id}')['in_flight_attempt_id'], 'ink-a')
        self.reject(409, 'outcome_conflict', room.plot, '/outcomes', {'attempt_id': 'empty-a', 'outcome': 'inked'})
        self.reject(404, 'unknown_attempt', room.plot, '/outcomes', {'attempt_id': 'absent', 'outcome': 'inked'})
        receipt = room.finish('ink-a')['receipt']
        self.assertEqual(room.seal()['receipts'], [receipt])

    def test_sequence_after_empty(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('A'), stroke('B')]))['task_id']
        room.draw(task_id, 'empty-a', 'A', 'empty')
        room.begin(task_id, 'ink-a', 'A')
        self.assertEqual(room.discard_outcome_body('ink-a', 'inked'), 200)
        first, = room.snapshot()['receipts']
        room.stop_plot()
        room.start_plot()
        self.assertEqual(room.finish('ink-a')['receipt'], first)
        second = room.draw(task_id, 'ink-b', 'B')['receipt']
        self.assertEqual([first['position'], second['position']], [1, 2])
        self.assertEqual(room.seal()['receipts'], [first, second])

    def test_restart_preserves(self):
        room = self.room
        original = room.mount()
        draft = room.preview([stroke('A')])
        old = room.freeze(draft['draft_id'])
        ticket = room.ticket(old['release_id'])
        task_id = room.pickup(ticket)['task_id']
        change = room.directory / 'change.json'
        change.write_text(json.dumps({'strokes': [stroke('A', color='red')]}), encoding='utf-8')
        with redirect_stdout(io.StringIO()):
            self.assertEqual(teacher_main(['revise', '--db', str(room.teacher_db),
                                          '--draft-id', draft['draft_id'], '--input', str(change)]), 0)
        first = room.draw(task_id, 'ink-a', 'A')
        room.stop_plot()
        room.stop_teacher()
        room.start_teacher('later-class')
        room.start_plot()
        paper = room.mount()
        self.assertEqual(paper['mount'], original['mount'])
        self.assertEqual((paper['state'], paper['ticket_id']), ('drawing', 'T'))
        self.assertEqual(room.teacher('/tickets/T'), ticket)
        self.assertEqual(room.teacher(f"/releases/{old['release_id']}"), old)
        self.assertEqual(room.teacher(f"/previews/{draft['draft_id']}")['strokes'][0]['color'], 'red')
        self.assertEqual(room.finish('ink-a'), first)
        delivered = room.seal()
        self.assertEqual(delivered['receipts'], [first['receipt']])
        room.stop_plot()
        room.stop_teacher()
        room.start_teacher('third-class')
        self.assertEqual(room.teacher('/sheets/P/delivery'), delivered)
        self.assertEqual(room.seal(), delivered)
        self.assertEqual(room.mount()['state'], 'delivered')

    def test_colocated_partial(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('Z'), stroke('A')]))['task_id']
        first = room.draw(task_id, 'ink-z', 'Z')['receipt']
        self.assertEqual(self.reject(409, 'missing_strokes', room.seal)['missing'], ['A'])
        self.reject(404, 'unknown_delivery', room.teacher, '/sheets/P/delivery')
        second = room.draw(task_id, 'ink-a', 'A')['receipt']
        self.assertEqual(room.seal()['receipts'], [first, second])

    def test_nonlexical_lookup(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('Z'), stroke('A')]))['task_id']
        z_receipt = room.draw(task_id, 'ink-z', 'Z')['receipt']
        a_receipt = room.draw(task_id, 'ink-a', 'A')['receipt']
        sealed = room.seal()
        self.assertEqual(sealed['receipts'], [z_receipt, a_receipt])
        self.assertEqual([(entry['stroke_id'], entry['position']) for entry in sealed['receipts']], [('Z', 1), ('A', 2)])
        self.assertEqual(room.teacher('/sheets/P/delivery'), sealed)
        self.assertEqual(room.teacher('/sheets/P/delivery'), sealed)
        self.assertEqual(room.teacher('/deliveries/D'), sealed)
        self.reject(409, 'paper_already_delivered', room.seal, 'second-delivery')
        self.reject(409, 'delivery_number_conflict', room.seal, 'D', 'wrong-ticket')
