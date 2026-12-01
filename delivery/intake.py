from service import ApiError, path_id, request_json


def fetch_plot_evidence(plot_url, ticket_id):
    path = f'/internal/tickets/{path_id(ticket_id)}/receipts'
    try:
        evidence = request_json(plot_url, path)
    except ApiError as exc:
        if exc.status == 404 and exc.response['error'] == 'plot_ticket_unclaimed':
            return None
        raise
    for field in ('task_id', 'ticket_id', 'paper_id', 'release_id'):
        if not isinstance(evidence.get(field), str) or not evidence[field]:
            raise ApiError(502, 'invalid_plot_evidence', field=field)
    if not isinstance(evidence.get('receipts'), list):
        raise ApiError(502, 'invalid_plot_evidence', field='receipts')
    return evidence
