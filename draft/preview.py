from uuid import uuid4

from draft.dependencies import stable_stroke_order
from draft.revisions import load_verified_revision, save_revision
from draft.strokes import read_strokes
from service import transaction
from sheet.bounds import make_bounds
from sheet.catalog import get_paper
from sheet.mount import fixed_paper


def _verify(paper, source):
    bounds = make_bounds(paper['width'], paper['height'], paper['orientation'])
    strokes = read_strokes(bounds, source)
    order = stable_stroke_order(strokes)
    return [stroke.as_json() for stroke in strokes], order


def create_preview(db, paper_id, source):
    with transaction(db):
        paper = fixed_paper(get_paper(db, paper_id))
        strokes, order = _verify(paper, source)
        return save_revision(db, 'd-' + uuid4().hex, paper, strokes, order, create=True)


def revise_preview(db, draft_id, source):
    with transaction(db):
        previous = load_verified_revision(db, draft_id)
        strokes, order = _verify(previous['paper'], source)
        return save_revision(db, draft_id, previous['paper'], strokes, order)
