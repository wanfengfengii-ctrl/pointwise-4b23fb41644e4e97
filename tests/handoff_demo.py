"""Business-request demonstration of one same-paper station handoff.

Runs the three independent stations (teacher, source plotter, destination
plotter), opens stroke A at the source, detaches the paper, hands off to the
destination, lets the destination pilot B while A is still unverified, then
reports the old attempt late and reads back the sealed delivery with the
paper-wide continuous ink sequence.
"""
import json

from handoff_fixture import Stations, begin_sample
from service import path_id


def _line(stage, **fields):
    print('POINTWISE_HANDOFF ' + json.dumps({'stage': stage, **fields}, ensure_ascii=False))


def demo():
    with Stations() as stations:
        sample = begin_sample(stations)
        handoff = stations.expect('source', '/handoffs', sample['unloaded'])
        _line('handoff_opened', handoff=handoff)
        installed = stations.expect('destination', '/handoffs/install', {
            'handoff': handoff, 'paper_id': 'lesson',
        })
        task_id = installed['task_id']
        pending = stations.expect('destination', f"/handoffs/{path_id('H')}")
        _line('installed', next_stroke_id=pending['next_stroke_id'],
              old_outcome=pending['old_outcome'])
        # Even with the source and teacher stopped, the destination pilots B.
        stations.stop('source')
        stations.stop('teacher')
        stations.expect('destination', '/strokes', {
            'task_id': task_id, 'attempt_id': 'early-b', 'stroke_id': 'B',
        })
        early = stations.expect('destination', '/outcomes', {
            'attempt_id': 'early-b', 'outcome': 'inked',
        })
        _line('early_inked_offline', receipt_id=early['receipt']['receipt_id'])
        stations.start('teacher')
        stations.start('source')
        old = stations.expect('destination', '/handoffs/H/outcomes', {
            'attempt_id': 'old-a', 'outcome': 'inked',
        })
        _line('old_outcome_finalized', outcome=old['outcome'], receipt_id=old['receipt'])
        delivery = stations.expect('teacher', '/deliveries', {
            'delivery_id': 'demo-delivery', 'ticket_id': 'T',
        })
        readback = stations.expect('teacher', '/deliveries/demo-delivery')
        assert readback == delivery
        _line('delivered',
              strokes=[receipt['stroke_id'] for receipt in delivery['receipts']],
              ink_sequence=delivery['ink_sequence'], handoff_id=delivery['handoff_id'])
    return 0


if __name__ == '__main__':
    raise SystemExit(demo())
