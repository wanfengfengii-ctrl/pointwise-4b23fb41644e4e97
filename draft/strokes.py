from dataclasses import dataclass

from service import ApiError
from sheet.bounds import contains_point


@dataclass(frozen=True)
class Stroke:
    stroke_id: str
    start: tuple[int, int]
    end: tuple[int, int]
    color: str
    requires: tuple[str, ...]
    ordinal: int

    def as_json(self):
        return {
            'stroke_id': self.stroke_id, 'start': list(self.start), 'end': list(self.end),
            'color': self.color, 'requires': list(self.requires), 'ordinal': self.ordinal,
        }


def _valid_name(value):
    return isinstance(value, str) and bool(value.strip()) and '\x00' not in value


def read_strokes(bounds, source):
    if not isinstance(source, list):
        raise ApiError(422, 'invalid_stroke_list', stroke_ids=[])
    strokes = []
    seen = set()
    for ordinal, entry in enumerate(source):
        if not isinstance(entry, dict) or not _valid_name(entry.get('stroke_id')):
            raise ApiError(422, 'invalid_stroke_id', stroke_ids=[], ordinal=ordinal)
        stroke_id = entry['stroke_id']
        if stroke_id in seen:
            raise ApiError(422, 'duplicate_stroke_id', stroke_ids=[stroke_id])
        start, end = entry.get('start'), entry.get('end')
        if not contains_point(bounds, start) or not contains_point(bounds, end):
            raise ApiError(422, 'invalid_endpoint', stroke_ids=[stroke_id])
        color = entry.get('color')
        if not isinstance(color, str) or not color.strip():
            raise ApiError(422, 'invalid_color', stroke_ids=[stroke_id])
        requires = entry.get('requires', [])
        if not isinstance(requires, list) or not all(_valid_name(key) for key in requires):
            raise ApiError(422, 'invalid_prerequisites', stroke_ids=[stroke_id])
        strokes.append(Stroke(stroke_id, tuple(start), tuple(end), color, tuple(dict.fromkeys(requires)), ordinal))
        seen.add(stroke_id)
    return strokes
