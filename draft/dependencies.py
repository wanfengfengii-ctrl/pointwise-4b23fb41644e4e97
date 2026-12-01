from heapq import heapify, heappop, heappush

from service import ApiError


def validate_dependencies(strokes):
    followers = {stroke.stroke_id: [] for stroke in strokes}
    indegree = {}
    invalid = {}
    for stroke in strokes:
        key = stroke.stroke_id
        indegree[key] = len(stroke.requires)
        for required in stroke.requires:
            if required == key or required not in followers:
                invalid.setdefault(key, []).append(required)
            else:
                followers[required].append(key)
    if invalid:
        raise ApiError(422, 'invalid_prerequisite_reference', stroke_ids=list(invalid), references=invalid)
    return indegree, followers


def _cycle_members(strokes, followers, remaining):
    # Two passes over the residual graph distinguish cyclic strokes from blocked followers.
    seen = set()
    finished = []
    for stroke in strokes:
        root = stroke.stroke_id
        if root not in remaining or root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(followers[root]))]
        while stack:
            key, edges = stack[-1]
            follower = next(edges, None)
            if follower is None:
                stack.pop()
                finished.append(key)
            elif follower in remaining and follower not in seen:
                seen.add(follower)
                stack.append((follower, iter(followers[follower])))

    prerequisites = {stroke.stroke_id: stroke.requires for stroke in strokes}
    seen.clear()
    cyclic = set()
    for root in reversed(finished):
        if root in seen:
            continue
        seen.add(root)
        group = [root]
        stack = [root]
        while stack:
            for required in prerequisites[stack.pop()]:
                if required in remaining and required not in seen:
                    seen.add(required)
                    group.append(required)
                    stack.append(required)
        if len(group) > 1:
            cyclic.update(group)
    return [stroke.stroke_id for stroke in strokes if stroke.stroke_id in cyclic]


def stable_stroke_order(strokes):
    indegree, followers = validate_dependencies(strokes)
    ordinals = {stroke.stroke_id: stroke.ordinal for stroke in strokes}
    ready = [(ordinals[key], key) for key, count in indegree.items() if count == 0]
    heapify(ready)
    order = []
    while ready:
        _, key = heappop(ready)
        order.append(key)
        for follower in followers[key]:
            indegree[follower] -= 1
            if indegree[follower] == 0:
                heappush(ready, (ordinals[follower], follower))
    if len(order) != len(strokes):
        remaining = {key for key, count in indegree.items() if count > 0}
        raise ApiError(422, 'dependency_cycle', stroke_ids=_cycle_members(strokes, followers, remaining))
    return order
