from tests.support import ClassroomTests, stroke


class DraftTests(ClassroomTests):
    def test_deterministic_order(self):
        room = self.room
        room.mount()
        draft = room.preview([stroke('A'), stroke('C'), stroke('B', requires=['A'])])
        self.assertEqual(draft['order'], ['A', 'C', 'B'])
        self.assertEqual([item['ordinal'] for item in draft['strokes']], [0, 1, 2])
        release = room.freeze(draft['draft_id'])
        self.assertEqual(release['order'], ['A', 'C', 'B'])
        self.assertEqual(release['strokes'][2]['requires'], ['A'])
        self.assertEqual(room.teacher(f"/releases/{release['release_id']}"), release)

    def test_ready_frontier(self):
        room = self.room
        room.mount()
        draft = room.preview([stroke('A'), stroke('B', requires=['A']), stroke('C')])
        self.assertEqual(draft['order'], ['A', 'B', 'C'])
        self.assertEqual(room.freeze(draft['draft_id'])['order'], ['A', 'B', 'C'])

    def test_cycle(self):
        room = self.room
        room.mount()
        error = self.reject(422, 'dependency_cycle', room.preview, [
            stroke('A', requires=['B']), stroke('B', requires=['A']), stroke('C', requires=['A']),
        ])
        self.assertEqual(error['stroke_ids'], ['A', 'B'])
        self.assertNotIn('draft_id', error)
        self.reject(404, 'unknown_draft', room.freeze, 'rejected-cycle')
        with self.subTest('two distinct cycles'):
            error = self.reject(422, 'dependency_cycle', room.preview, [
                stroke('A', requires=['B']), stroke('B', requires=['A']),
                stroke('C', requires=['D']), stroke('D', requires=['C']),
            ])
            self.assertEqual(error['stroke_ids'], ['A', 'B', 'C', 'D'])

    def test_unknown_prerequisite(self):
        self.room.mount()
        for required in ('missing', 'A'):
            with self.subTest(required=required):
                error = self.reject(422, 'invalid_prerequisite_reference', self.room.preview,
                                    [stroke('A', requires=[required])])
                self.assertEqual(error['stroke_ids'], ['A'])
                self.assertEqual(error['references'], {'A': [required]})
