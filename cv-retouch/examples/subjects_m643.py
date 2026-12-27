"""Group native preview boxes, then select one subject for a restricted round."""
import math
from numbers import Integral


def _subject_duplicate(a, b):
    x, y, w, h = a
    u, v, p, q = b
    overlap = max(0, min(x+w, u+p)-max(x, u)) * max(0, min(y+h, v+q)-max(y, v))
    # Different orientations sometimes produce nested boxes at the same site.
    if (overlap >= .89*min(w*h,p*q) and min(w*h,p*q) >= .30*max(w*h,p*q)
            and abs((x+w/2)-(u+p/2)) < .30*max(w,p)
            and abs((y+h/2)-(v+q/2)) < .30*max(h,q)):
        return True
    return (overlap >= .42 * (w*h+p*q-overlap)
            and abs((x+w/2)-(u+p/2)) < .32*min(w, p)
            and abs((y+h/2)-(v+q/2)) < .32*min(h, q))


def _subject_key(hit):
    # Break score ties independently of proposal order and detector scale.
    return (-hit["score"], -hit["scale"], hit["turn"], hit["native"], hit["box"])


def _subject_center(hit):
    x, y, w, h = hit["native"]
    return (x+w/2, y+h/2, _subject_key(hit))


def choose_subject(hits, selection, meta):
    """Return the selected hit (or None) and all numbered candidates.

    Number from left to right in the unrotated preview. Keep weak proposals
    visible for exclusion. Each lock_box is the union of the cluster's boxes.
    """
    proposals = []
    for raw in hits:
        score, scale = float(raw["score"]), float(raw["scale"])
        if not (0 <= score <= 1 and math.isfinite(scale) and scale > 0
                and raw["turn"] in (0, 1, -1, 2)):
            raise ValueError("Invalid face proposal")
        hit = dict(turn=int(raw["turn"]), score=score, scale=scale)
        for key in ("box", "native"):
            rect = tuple(round(float(v)) for v in raw[key])
            if len(rect) != 4 or min(rect[:2]) < 0 or min(rect[2:]) <= 0:
                raise ValueError("Invalid preview rectangle")
            hit[key] = rect
        proposals.append(hit)

    clusters = []
    for hit in sorted(proposals, key=_subject_key):
        # Complete linkage prevents one overlapping box from joining two people.
        for group in clusters:
            if all(_subject_duplicate(hit["native"], h["native"]) for h in group):
                group.append(hit)
                break
        else:
            clusters.append([hit])

    subjects = []
    for index, group in enumerate(sorted(clusters, key=lambda g: _subject_center(g[0])), 1):
        best = group[0]
        boxes = [h["native"] for h in group]
        x, y = min(a for a,b,w,h in boxes), min(b for a,b,w,h in boxes)
        r, b = max(a+w for a,b,w,h in boxes), max(b+h for a,b,w,h in boxes)
        eligible = best["score"] >= .80 and min(best["box"][2:]) >= 32
        subjects.append(dict(best, id=index, hits=len(group), eligible=eligible,
                             lock_box=(x, y, r-x, b-y)))

    valid_id = isinstance(selection, Integral) and not isinstance(selection, bool)
    selected = None
    if selection is not None:
        if not valid_id or not 1 <= selection <= len(subjects):
            reason = "unknown_subject"
        elif not subjects[selection-1]["eligible"]:
            reason = "weak_or_small"
        else:
            selected = subjects[selection-1]
            reason = "explicit"
    elif not subjects:
        reason = "no_detection"
    elif len(subjects) > 1:
        # Keep even weak proposals as protected boxes. A weak score
        # outside the only repeatedly detected face cannot win selection.
        credible = [s for s in subjects if s['score'] >= .80]
        if (len(credible) == 1 and credible[0]['eligible']
                and credible[0]['hits'] >= 2 and credible[0]['score'] >= .85):
            selected = credible[0]
            reason = "single_supported"
        else:
            reason = "ambiguous_faces"
    elif not subjects[0]["eligible"]:
        reason = "weak_or_small"
    else:
        selected = subjects[0]
        reason = "single"
    meta["subjects"] = subjects
    meta["selection"] = dict(requested=int(selection) if valid_id else None,
                             selected=selected["id"] if selected else None,
                             reason=reason, hits=len(proposals))
    return selected, subjects
