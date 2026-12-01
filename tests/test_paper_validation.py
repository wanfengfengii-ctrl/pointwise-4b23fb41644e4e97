from tests.support import ClassroomTests, stroke


class PaperValidationTests(ClassroomTests):
    def test_mount_repeat(self):
        room = self.room
        original = room.mount()
        self.assertEqual(original['bounds'], {'x_min': 0, 'y_min': 0, 'x_max': 10, 'y_max': 8})
        self.assertEqual(original['mount']['session_id'], 'evening')
        self.assertEqual(room.mount(), original)
        self.reject(409, 'paper_specification_conflict', room.mount, width=9)
        self.reject(400, 'invalid_dimensions', room.mount, 'Q', 0)
        self.reject(400, 'invalid_dimensions', room.mount, 'Q', True)
        self.reject(400, 'invalid_orientation', room.mount, 'Q', orientation='diagonal')
        self.assertEqual(room.teacher('/sheets/P'), original)

    def test_edge_endpoint(self):
        room = self.room
        room.mount()
        draft = room.preview([stroke('edge', start=(0, 1), end=(10, 1)),
                              stroke('upright', start=(0, 0), end=(0, 8))])
        release = room.freeze(draft['draft_id'])
        self.assertEqual(release['order'], ['edge', 'upright'])
        self.assertEqual(release['strokes'][0]['end'], [10, 1])
        self.assertEqual(release['strokes'][1]['end'], [0, 8])
        error = self.reject(422, 'invalid_endpoint', room.preview, [stroke('edge', end=(11, 1))])
        self.assertEqual(error['stroke_ids'], ['edge'])

    def test_invalid_stroke(self):
        room = self.room
        room.mount()
        for end in (None, [-1, 1], [1, 9], [True, 1], [1.0, 2], [4]):
            with self.subTest(end=end):
                data = {**stroke('bad'), 'end': end}
                error = self.reject(422, 'invalid_endpoint', room.preview, [data])
                self.assertEqual(error['stroke_ids'], ['bad'])
        error = self.reject(422, 'duplicate_stroke_id', room.preview, [stroke('A'), stroke('A')])
        self.assertEqual(error['stroke_ids'], ['A'])
        self.reject(404, 'unknown_paper', room.preview, [stroke('A')], 'unknown')

    def test_empty_draft(self):
        self.room.mount()
        draft = self.room.preview([])
        self.assertEqual(draft['order'], [])
        self.reject(422, 'empty_draft', self.room.freeze, draft['draft_id'])
        self.assertEqual(self.room.teacher(f"/previews/{draft['draft_id']}"), draft)
