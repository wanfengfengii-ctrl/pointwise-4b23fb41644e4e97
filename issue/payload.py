from dataclasses import dataclass

from service import ApiError, identifier


@dataclass(frozen=True)
class TicketPayload:
    ticket_id: str
    paper: dict
    release: dict

    @property
    def paper_id(self):
        return self.paper['paper_id']

    @property
    def release_id(self):
        return self.release['release_id']

    def as_json(self):
        return {'ticket_id': self.ticket_id, 'paper': self.paper, 'release': self.release}


def make_ticket_payload(ticket_id, paper, release):
    return TicketPayload(ticket_id, paper, release)


def read_ticket_payload(body):
    if not isinstance(body, dict) or body.keys() != {'ticket_id', 'paper', 'release'}:
        raise ApiError(400, 'invalid_ticket_payload')
    paper, release = body['paper'], body['release']
    if not isinstance(paper, dict) or not isinstance(release, dict):
        raise ApiError(400, 'invalid_ticket_payload')
    identifier(paper, 'paper_id')
    identifier(release, 'release_id')
    if not isinstance(release.get('order'), list) or not isinstance(release.get('strokes'), list):
        raise ApiError(400, 'invalid_ticket_payload')
    return TicketPayload(identifier(body, 'ticket_id'), paper, release)
