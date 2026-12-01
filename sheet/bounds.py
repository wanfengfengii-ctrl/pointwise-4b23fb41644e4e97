from dataclasses import dataclass

from service import ApiError


@dataclass(frozen=True)
class PaperBounds:
    width: int
    height: int
    orientation: str

    def as_json(self):
        return {'x_min': 0, 'y_min': 0, 'x_max': self.width, 'y_max': self.height}


def make_bounds(width, height, orientation):
    if type(width) is not int or type(height) is not int or min(width, height) <= 0:
        raise ApiError(400, 'invalid_dimensions')
    if orientation not in ('portrait', 'landscape'):
        raise ApiError(400, 'invalid_orientation')
    return PaperBounds(width, height, orientation)


def contains_point(bounds, point):
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        return False
    x, y = point
    return type(x) is int and type(y) is int and 0 <= x <= bounds.width and 0 <= y <= bounds.height
