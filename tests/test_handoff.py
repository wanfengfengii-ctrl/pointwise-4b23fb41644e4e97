import unittest

from handoff_fixture import Stations, begin_sample
from plot.geometry import segments_intersect
from tests.support import stroke


class HandoffGeometryTests(unittest.TestCase):
    def test_closed_segment_predicates(self):
        self.assertTrue(segments_intersect(((0, 0), (2, 0)), ((2, 0), (2, 2))))
        self.assertTrue(segments_intersect(((0, 0), (2, 2)), ((0, 2), (2, 0))))
        self.assertTrue(segments_intersect(((0, 0), (2, 0)), ((1, 0), (3, 0))))
        self.assertTrue(segments_intersect(((0, 1), (2, 1)), ((1, 0), (1, 2))))
        self.assertFalse(segments_intersect(((0, 0), (2, 0)), ((0, 2), (2, 2))))
        self.assertFalse(segments_intersect(((0, 0), (1, 0)), ((2, 0), (3, 0))))


class HandoffFlowTests(unittest.TestCase):
    def setUp(self):
        self.stations = self.enterContext(Stations())

    def _begin(self, variant='separate'):
        return begin_sample(self.stations, variant)

    def _install(self, sample):
        handoff = self.stations.expect('source', '/handoffs', sample['unloaded'])
        installed = self.stations.expect('destination', '/handoffs/install', {
            'handoff': handoff, 'paper_id': 'lesson',
        })
        return handoff, installed

    def test_inked_old_stroke_with_early_pilot(self):
        sample = self._begin()
        handoff, installed = self._install(sample)
        view = self.stations.expect('destination', '/handoffs/H')
        self.assertEqual(view['old_outcome'], None)
        self.assertEqual(view['next_stroke_id'], 'B')
        self.stations.expect('destination', '/strokes', {
            'task_id': installed['task_id'], 'attempt_id': 'early-b', 'stroke_id': 'B',
        })
        self.stations.expect('destination', '/outcomes',
                             {'attempt_id': 'early-b', 'outcome': 'inked'})
        # A second early attempt is refused while the old stroke is pending.
        status, body = self.stations.request('destination', '/strokes', {
            'task_id': installed['task_id'], 'attempt_id': 'early-b2', 'stroke_id': 'B',
        })
        self.assertEqual(status, 409)
        result = self.stations.expect('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'inked',
        })
        self.assertEqual(result['outcome'], 'inked')
        self.assertIsNotNone(result['receipt'])
        delivery = self.stations.expect('teacher', '/deliveries',
                                        {'delivery_id': 'D', 'ticket_id': 'T'})
        self.assertEqual([r['stroke_id'] for r in delivery['receipts']], ['A', 'B'])
        self.assertEqual([p['position'] for p in delivery['ink_sequence']], [1, 2])
        self.assertEqual(delivery['handoff_id'], 'H')
        # Original first receipts stay bound to their original stations.
        self.assertEqual(delivery['receipts'][0]['task_id'], handoff['source_task_id'])
        self.assertEqual(delivery['receipts'][1]['attempt_id'], 'early-b')

    def test_empty_old_stroke_is_redrawn_after_early_settles(self):
        sample = self._begin()
        handoff, installed = self._install(sample)
        self.stations.expect('destination', '/strokes', {
            'task_id': installed['task_id'], 'attempt_id': 'early-b', 'stroke_id': 'B',
        })
        self.stations.expect('destination', '/outcomes',
                             {'attempt_id': 'early-b', 'outcome': 'inked'})
        self.stations.expect('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'empty',
        })
        view = self.stations.expect('destination', '/handoffs/H')
        self.assertEqual(view['next_stroke_id'], 'A')
        self.stations.expect('destination', '/strokes', {
            'task_id': installed['task_id'], 'attempt_id': 'redo-a', 'stroke_id': 'A',
        })
        self.stations.expect('destination', '/outcomes',
                             {'attempt_id': 'redo-a', 'outcome': 'inked'})
        delivery = self.stations.expect('teacher', '/deliveries',
                                        {'delivery_id': 'D', 'ticket_id': 'T'})
        # Actual ink order: B first (early), redrawn A second.
        self.assertEqual([r['stroke_id'] for r in delivery['receipts']], ['B', 'A'])
        self.assertEqual([p['position'] for p in delivery['ink_sequence']], [1, 2])

    def test_prerequisite_and_touch_variants_block_early_pilot(self):
        for variant in ('prerequisite', 'touch'):
            with self.subTest(variant=variant):
                with Stations() as stations:
                    sample = begin_sample(stations, variant)
                    handoff = stations.expect('source', '/handoffs', sample['unloaded'])
                    installed = stations.expect('destination', '/handoffs/install', {
                        'handoff': handoff, 'paper_id': 'lesson',
                    })
                    view = stations.expect('destination', '/handoffs/H')
                    self.assertIsNone(view['next_stroke_id'])
                    status, _ = stations.request('destination', '/strokes', {
                        'task_id': installed['task_id'], 'attempt_id': 'early-b', 'stroke_id': 'B',
                    })
                    self.assertEqual(status, 409)

    def test_offline_early_pilot_then_pending_and_reconnect(self):
        sample = self._begin()
        handoff, installed = self._install(sample)
        self.stations.stop('source')
        self.stations.stop('teacher')
        self.stations.expect('destination', '/strokes', {
            'task_id': installed['task_id'], 'attempt_id': 'early-b', 'stroke_id': 'B',
        })
        self.stations.expect('destination', '/outcomes',
                             {'attempt_id': 'early-b', 'outcome': 'inked'})
        status, body = self.stations.request('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'inked',
        })
        self.assertEqual(status, 202)
        self.assertEqual(body['error'], 'outcome_pending')
        self.stations.start('teacher')
        self.stations.start('source')
        result = self.stations.expect('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'inked',
        })
        self.assertEqual(result['outcome'], 'inked')
        delivery = self.stations.expect('teacher', '/deliveries',
                                        {'delivery_id': 'D', 'ticket_id': 'T'})
        self.assertEqual([r['stroke_id'] for r in delivery['receipts']], ['A', 'B'])

    def test_single_final_outcome_enforced_everywhere(self):
        sample = self._begin()
        self._install(sample)
        self.stations.expect('source', '/handoffs/H/outcomes',
                             {'attempt_id': 'old-a', 'outcome': 'inked'})
        status, _ = self.stations.request('source', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'empty',
        })
        self.assertEqual(status, 409)
        status, _ = self.stations.request('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'empty',
        })
        self.assertEqual(status, 409)

    def test_replay_and_restart_preserve_handoff(self):
        sample = self._begin()
        self.stations.request('source', '/handoffs', sample['unloaded'], discard=True)
        handoff = self.stations.expect('source', '/handoffs', sample['unloaded'])
        first = self.stations.expect('destination', '/handoffs/install', {
            'handoff': handoff, 'paper_id': 'lesson',
        })
        second = self.stations.expect('destination', '/handoffs/install', {
            'handoff': handoff, 'paper_id': 'lesson',
        })
        self.assertEqual(first, second)
        for name in ('source', 'destination', 'teacher'):
            self.stations.stop(name)
        for name in ('teacher', 'source', 'destination'):
            self.stations.start(name)
        view = self.stations.expect('destination', '/handoffs/H')
        self.assertEqual(view['handoff_id'], 'H')
        self.assertIsNone(view['old_outcome'])

    def test_ordinary_pickup_and_source_pen_blocked(self):
        sample = self._begin()
        self._install(sample)
        for station in ('source', 'destination'):
            status, _ = self.stations.request(station, '/pickups', {
                'paper_id': 'lesson', 'ticket': sample['ticket'],
            })
            self.assertEqual(status, 409)
        status, _ = self.stations.request('source', '/strokes', {
            'task_id': sample['task_id'], 'attempt_id': 'x', 'stroke_id': 'B',
        })
        self.assertEqual(status, 409)

    def test_delivery_pending_until_evidence_complete(self):
        sample = self._begin()
        self._install(sample)
        status, body = self.stations.request('teacher', '/deliveries',
                                             {'delivery_id': 'D', 'ticket_id': 'T'})
        self.assertEqual(status, 202)
        self.assertIn('old_outcome', body['missing'])

    def test_handoff_requires_one_open_attempt(self):
        sample = self._begin()
        # Settle the only in-flight attempt first.
        self.stations.expect('source', '/outcomes',
                             {'attempt_id': 'old-a', 'outcome': 'inked'})
        status, _ = self.stations.request('source', '/handoffs', sample['unloaded'])
        self.assertEqual(status, 409)

    def test_empty_old_stroke_unblocks_prerequisite_after_redraw(self):
        # A (old), B requires A, C independent; fixed order A, B, C.
        stations = self.stations
        a = stroke('A', start=(0, 0), end=(2, 0))
        b = stroke('B', start=(0, 2), end=(2, 2), requires=['A'])
        c = stroke('C', start=(0, 4), end=(2, 4))
        stations.expect('teacher', '/sheets',
                        {'paper_id': 'lesson', 'width': 10, 'height': 8, 'orientation': 'landscape'})
        draft = stations.expect('teacher', '/previews',
                                {'paper_id': 'lesson', 'strokes': [a, b, c]})
        self.assertEqual(draft['order'], ['A', 'B', 'C'])
        release = stations.expect('teacher', '/releases', {'draft_id': draft['draft_id']})
        ticket = stations.expect('teacher', '/tickets', {
            'ticket_id': 'T', 'paper_id': 'lesson', 'release_id': release['release_id'],
        })
        task = stations.expect('source', '/pickups', {'paper_id': 'lesson', 'ticket': ticket})
        stations.expect('source', '/strokes',
                        {'task_id': task['task_id'], 'attempt_id': 'old-a', 'stroke_id': 'A'})
        handoff = stations.expect('source', '/handoffs', {
            'task_id': task['task_id'], 'handoff_id': 'H', 'detach_id': 'det',
        })
        installed = stations.expect('destination', '/handoffs/install',
                                    {'handoff': handoff, 'paper_id': 'lesson'})
        tid = installed['task_id']
        stations.expect('source', '/handoffs/H/outcomes',
                        {'attempt_id': 'old-a', 'outcome': 'empty'})
        drawn = []
        for _ in range(5):
            view = stations.expect('destination', '/handoffs/H')
            nxt = view['next_stroke_id']
            if nxt is None:
                break
            aid = 'draw-' + nxt.lower()
            stations.expect('destination', '/strokes',
                            {'task_id': tid, 'attempt_id': aid, 'stroke_id': nxt})
            stations.expect('destination', '/outcomes', {'attempt_id': aid, 'outcome': 'inked'})
            drawn.append(nxt)
        self.assertEqual(drawn, ['A', 'B', 'C'])
        delivery = stations.expect('teacher', '/deliveries',
                                   {'delivery_id': 'D', 'ticket_id': 'T'})
        self.assertEqual([r['stroke_id'] for r in delivery['receipts']], ['A', 'B', 'C'])
        self.assertEqual([p['position'] for p in delivery['ink_sequence']], [1, 2, 3])


if __name__ == '__main__':
    unittest.main()
