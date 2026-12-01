from service import ApiError, json_text


def check_coverage(ticket, evidence):
    order = ticket.release['order']
    if evidence is None:
        raise ApiError(409, 'missing_strokes', missing=order)
    binding = {'ticket_id': ticket.ticket_id, 'paper_id': ticket.paper_id, 'release_id': ticket.release_id}
    if any(evidence[field] != value for field, value in binding.items()):
        raise ApiError(409, 'evidence_binding_conflict', ticket_id=ticket.ticket_id)
    receipts = evidence['receipts']
    if len(receipts) > len(order):
        raise ApiError(409, 'extra_receipts', ticket_id=ticket.ticket_id)

    binding['task_id'] = evidence['task_id']
    strokes = {stroke['stroke_id']: stroke for stroke in ticket.release['strokes']}
    ids = {'attempt_id': set(), 'receipt_id': set()}
    for position, (expected, receipt) in enumerate(zip(order, receipts), start=1):
        if not isinstance(receipt, dict):
            raise ApiError(409, 'invalid_receipt', position=position)
        if any(receipt.get(field) != value for field, value in binding.items()):
            raise ApiError(409, 'receipt_binding_conflict', position=position)
        if receipt.get('stroke_id') != expected or type(receipt.get('position')) is not int or receipt['position'] != position:
            raise ApiError(409, 'receipt_order_conflict', position=position, stroke_id=expected)
        for field in ('start', 'end', 'color'):
            if json_text(receipt.get(field)) != json_text(strokes[expected][field]):
                raise ApiError(409, 'receipt_stroke_conflict', position=position, stroke_id=expected, field=field)
        for field, seen in ids.items():
            value = receipt.get(field)
            if not isinstance(value, str) or not value or value in seen:
                raise ApiError(409, 'invalid_receipt_identity', position=position, field=field)
            seen.add(value)
    if len(receipts) != len(order):
        raise ApiError(409, 'missing_strokes', missing=order[len(receipts):])
    return receipts
