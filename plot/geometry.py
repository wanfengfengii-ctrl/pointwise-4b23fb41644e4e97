"""Integer geometry for the same-paper station handoff.

The early (pilot) stroke may only be attempted while the old stroke is still
unverified when the two closed line segments share no point.  All classroom
coordinates are integers, so the predicates here stay in integer arithmetic.
"""


def _point(point):
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        return None
    x, y = point
    if type(x) is not int or type(y) is not int:
        return None
    return x, y


def _cross(ax, ay, bx, by):
    return ax * by - ay * bx


def segments_intersect(first, second):
    """Return True when two closed segments have any common point."""
    start_a = _point(first[0])
    end_a = _point(first[1])
    start_b = _point(second[0])
    end_b = _point(second[1])
    if None in (start_a, end_a, start_b, end_b):
        raise ValueError('invalid segment endpoints')
    ax, ay = start_a
    bx, by = end_a
    cx, cy = start_b
    dx, dy = end_b
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    r_cross_s = _cross(rx, ry, sx, sy)
    q_minus_p_x, q_minus_p_y = cx - ax, cy - ay
    if r_cross_s != 0:
        # Proper (or boundary) intersection when both parameters lie in [0, 1].
        t_num = _cross(q_minus_p_x, q_minus_p_y, sx, sy)
        u_num = _cross(q_minus_p_x, q_minus_p_y, rx, ry)
        if r_cross_s > 0:
            in_range = 0 <= t_num <= r_cross_s and 0 <= u_num <= r_cross_s
        else:
            in_range = r_cross_s <= t_num <= 0 and r_cross_s <= u_num <= 0
        return in_range
    # Parallel lines: collinear when (q-p) x r == 0.
    if _cross(q_minus_p_x, q_minus_p_y, rx, ry) != 0:
        return False
    # Collinear segments overlap when their projections on both axes overlap.
    def overlap(lo1, hi1, lo2, hi2):
        return max(lo1, lo2) <= min(hi1, hi2)

    return (overlap(min(ax, bx), max(ax, bx), min(cx, dx), max(cx, dx))
            and overlap(min(ay, by), max(ay, by), min(cy, dy), max(cy, dy)))
