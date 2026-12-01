"""Coverage and continuous ink numbering for papers finished via handoff."""
from issue.handoffs import _decode
from service import ApiError, json_text, path_id, request_json


class DeliveryPending(ApiError):
    def __init__(self, missing):
        super().__init__(202, 'delivery_pending', missing=missing)
        self.missing = missing


def _station_evidence(record, url, ticket_id):
    if not url:
        return None
    path = f'/internal/tickets/{path_id(ticket_id)}/receipts'
    try:
        evidence = request_json(url, path)
    except ApiError as exc:
        if exc.status == 404 and exc.response.get('error') == 'plot_ticket_unclaimed':
            return None
        if exc.status == 503:
            return None
        raise
    return evidence


def _validate_binding(evidence, ticket, task_id):
    binding = {'ticket_id': ticket.ticket_id, 'paper_id': ticket.paper_id,
               'release_id': ticket.release_id, 'task_id': task_id}
    if any(evidence.get(field) != value for field, value in binding.items()):
        raise ApiError(409, 'evidence_binding_conflict', ticket_id=ticket.ticket_id)
    if not isinstance(evidence.get('receipts'), list):
        raise ApiError(502, 'invalid_plot_evidence', field='receipts')
    return evidence['receipts']


def seal_handoff_delivery(db, ticket):
    record = get_registry_by_ticket(db, ticket.ticket_id)
    if record is None:
        return None
    missing = []
    if record['destination_task_id'] is None:
        missing.append('handoff_install')
    if record['old_outcome'] is None:
        missing.append('old_outcome')
    order = ticket.release['order']
    source_receipts = []
    destination_receipts = []
    source_evidence = _station_evidence(record, record['source_url'], ticket.ticket_id)
    if source_evidence is not None:
        source_receipts = _validate_binding(source_evidence, ticket, record['source_task_id'])
    elif record['old_receipt'] is not None:
        # Source station stays offline: the teacher retains its first receipt.
        source_receipts = [record['old_receipt']]
    elif record['old_outcome'] == 'inked':
        missing.append('source_evidence')
    if record['destination_task_id'] is not None:
        destination_evidence = _station_evidence(
            record, record['destination_url'], ticket.ticket_id)
        if destination_evidence is not None:
            destination_receipts = _validate_binding(
                destination_evidence, ticket, record['destination_task_id'])
        else:
            missing.append('destination_evidence')
    if missing:
        raise DeliveryPending(missing)
    # Original first receipts stay bound to their own stations; the paper-wide
    # sequence numbers every real ink mark continuously from 1.
    ordered = list(source_receipts) + list(destination_receipts)
    strokes = {stroke['stroke_id']: stroke for stroke in ticket.release['strokes']}
    seen_strokes = set()
    seen_attempts = set()
    seen_receipts = set()
    for receipt in ordered:
        stroke_id = receipt.get('stroke_id')
        if stroke_id not in strokes or stroke_id in seen_strokes:
            raise ApiError(409, 'receipt_order_conflict', stroke_id=stroke_id)
        for field, collection in (('attempt_id', seen_attempts), ('receipt_id', seen_receipts)):
            value = receipt.get(field)
            if not isinstance(value, str) or not value or value in collection:
                raise ApiError(409, 'invalid_receipt_identity', field=field)
            collection.add(value)
        stroke = strokes[stroke_id]
        for field in ('start', 'end', 'color'):
            if json_text(receipt.get(field)) != json_text(stroke[field]):
                raise ApiError(409, 'receipt_stroke_conflict', stroke_id=stroke_id, field=field)
        seen_strokes.add(stroke_id)
    absent = [stroke_id for stroke_id in order if stroke_id not in seen_strokes]
    if absent:
        raise DeliveryPending(absent)
    ink_sequence = [
        {'position': position, 'receipt_id': receipt['receipt_id']}
        for position, receipt in enumerate(ordered, start=1)
    ]
    return {
        'handoff_id': record['handoff_id'], 'receipts': ordered, 'ink_sequence': ink_sequence,
    }


def get_registry_by_ticket(db, ticket_id):
    row = db.execute('SELECT * FROM handoff_registry WHERE ticket_id = ?', (ticket_id,)).fetchone()
    if row is None:
        return None
    return _decode(row)
