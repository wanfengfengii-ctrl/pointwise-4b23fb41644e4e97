from service import ApiError, json_value


def _read_delivery(row, *, missing_ok, **identity):
    if row is None:
        if missing_ok:
            return None
        raise ApiError(404, 'unknown_delivery', **identity)
    return json_value(row['document'])


def read_delivery_by_paper(db, paper_id, *, missing_ok=False):
    row = db.execute('SELECT document FROM deliveries WHERE paper_id = ?', (paper_id,)).fetchone()
    return _read_delivery(row, missing_ok=missing_ok, paper_id=paper_id)


def read_delivery_by_id(db, delivery_id, *, missing_ok=False):
    row = db.execute('SELECT document FROM deliveries WHERE delivery_id = ?', (delivery_id,)).fetchone()
    return _read_delivery(row, missing_ok=missing_ok, delivery_id=delivery_id)
