from tests.support import ClassroomTests, stroke


class DeliveryTests(ClassroomTests):
    def test_empty_attempt(self):
        room = self.room
        ticket = room.prepare([stroke('A'), stroke('B', requires=['A'])])
        task_id = room.pickup(ticket)['task_id']
        first = room.draw(task_id, 't-a', 'A')['receipt']
        empty = room.draw(task_id, 't-b-empty', 'B', 'empty')
        self.assertEqual(empty['outcome'], 'empty')
        self.assertIsNone(empty['receipt'])
        self.assertEqual(room.plot(f'/tasks/{task_id}')['next_stroke_id'], 'B')
        self.assertEqual(self.reject(409, 'missing_strokes', room.seal)['missing'], ['B'])
        self.assertEqual(room.teacher('/sheets/P')['state'], 'drawing')
        self.reject(404, 'unknown_delivery', room.teacher, '/sheets/P/delivery')
        second = room.draw(task_id, 't-b-retry', 'B')['receipt']
        delivery = room.seal()
        self.assertEqual(delivery['release_id'], ticket['release']['release_id'])
        self.assertEqual(delivery['receipts'], [first, second])
        self.assertEqual([entry['position'] for entry in delivery['receipts']], [1, 2])
        self.assertEqual(room.teacher('/sheets/P/delivery'), delivery)
        self.assertEqual(room.teacher('/sheets/P')['state'], 'delivered')

    def test_lost_outcome_reply(self):
        room = self.room
        task_id = room.pickup(room.prepare([stroke('A')]))['task_id']
        room.begin(task_id, 't-a', 'A')
        self.assertEqual(room.discard_outcome_body('t-a', 'inked'), 200)
        original = room.snapshot()['receipts']
        self.assertEqual(len(original), 1)
        room.stop_plot()
        room.start_plot()
        replayed = room.finish('t-a')
        self.assertEqual(replayed['receipt'], original[0])
        self.assertEqual(replayed['receipt']['position'], 1)
        self.assertEqual(room.begin(task_id, 't-a', 'A'), replayed)
        self.reject(409, 'outcome_conflict', room.plot, '/outcomes', {'attempt_id': 't-a', 'outcome': 'empty'})
        self.assertEqual(room.seal()['receipts'], original)

    def test_colocated_strokes(self):
        room = self.room
        ticket = room.prepare([stroke('A'), stroke('C')])
        task_id = room.pickup(ticket)['task_id']
        first = room.draw(task_id, 't-a', 'A')['receipt']
        second = room.draw(task_id, 't-c', 'C')['receipt']
        self.assertEqual((first['start'], first['end'], first['color']),
                         (second['start'], second['end'], second['color']))
        self.assertNotEqual(first['receipt_id'], second['receipt_id'])
        self.assertEqual([first['stroke_id'], second['stroke_id']], ['A', 'C'])
        delivery = room.seal()
        self.assertEqual(delivery['receipts'], [first, second])
        self.assertEqual(room.teacher('/sheets/P/delivery'), delivery)
        self.assertEqual(room.teacher('/deliveries/D'), delivery)
