from service import ApiError, transaction
from sheet.bounds import make_bounds
from sheet.catalog import get_paper, register_paper


def mount_paper(db, paper_id, width, height, orientation, session_id):
    bounds = make_bounds(width, height, orientation)
    with transaction(db):
        return register_paper(db, paper_id, bounds, session_id)


def require_mounted_paper(db, paper_id):
    paper = get_paper(db, paper_id)
    if not paper['mount']['mount_id'] or not paper['mount']['session_id']:
        raise ApiError(409, 'paper_not_mounted', paper_id=paper_id)
    return paper


def fixed_paper(paper):
    return {field: paper[field] for field in ('paper_id', 'width', 'height', 'orientation', 'bounds', 'mount')}
