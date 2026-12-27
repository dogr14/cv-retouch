"""Retry sideways portraits on the preview grid. Never rotate the deliverable."""
import numpy as np
import changzhao as cz


def restore_points(points, shape, turn):
    h, w = shape[:2]
    x, y = points.T
    if turn == 1:
        return np.column_stack((w - 1 - y, x))
    if turn == -1:
        return np.column_stack((y, h - 1 - x))
    raise ValueError("Expected a quarter turn")


def orientation(small, probs, names, geometry, meta):
    skin = probs[..., names.index("face_skin")]
    meta["quarter_turn"] = 0
    # Preserve a supported face and avoid reinterpreting profiles as frontal faces.
    if geometry is not None:
        f = geometry[0]
        nose = (f[30] * np.array(skin.shape[::-1]) / small.shape[1::-1]).astype(int)
        if skin[nose[1], nose[0]] >= .35:
            return geometry, probs
    elif (skin > .72).sum() >= 12:
        return geometry, probs

    trials = meta["orientation_trials"] = []
    choices = []
    for turn in (1, -1):
        frame = np.ascontiguousarray(np.rot90(small, turn))
        evidence, classes, _ = cz.segment(frame, gpu="RTX 2060", scores=True)
        face = evidence[..., classes.index("face_skin")]
        area = int((face > .72).sum())
        info = dict(turn=turn, face_pixels=area)
        trials.append(info)
        if area < 12 or not np.isfinite(evidence).all():
            continue
        candidate = locate(frame, evidence, classes, info)
        if candidate is None or info["score"] < .60:
            continue
        f, left, right, span = candidate
        nose = (f[30] * np.array(face.shape[::-1]) / frame.shape[1::-1]).astype(int)
        if face[nose[1], nose[0]] < .72 or (right-left)[0] < .72*span:
            continue
        fixed = restore_points(f, small.shape, turn)
        eyes = restore_points(np.stack([left, right]), small.shape, turn)
        choices.append(((fixed, eyes[0], eyes[1], span), np.rot90(evidence, -turn), info))
    if len(choices) != 1:
        if choices:
            meta["pose_reason"] = "ambiguous_orientation"
            return None, probs
        return geometry, probs
    corrected, scores, info = choices[0]
    meta["original_pose"] = {key: meta.pop(key) for key in list(meta)
                             if key.startswith("pose_") or key in ("score", "eye_px", "nose_ratio")}
    meta.update(info, quarter_turn=info["turn"])
    return corrected, scores
