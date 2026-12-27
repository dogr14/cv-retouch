"""Dense feature locks in upright native crop coordinates."""
import hashlib
import cv2 as cv
import numpy as np


_M643_OVAL = [10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,
              377,152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109]
_M643_EYES = ([33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246],
              [263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466])
_M643_BROWS = ([70,63,105,66,107,55,65,52,53,46],
               [300,293,334,296,336,285,295,282,283,276])
_M643_LIPS = [61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146]
_M643_NOSE = [168,6,197,195,5,4,1,2,98,327,129,358,49,279,64,294]


def _m643_masks(shape, xy, d):
    # Hull each side separately so paired features never bridge the face.
    points = np.rint(xy).astype(np.int32)

    def padded(groups, radius):
        canvas = np.ones(shape, np.uint8)
        for group in groups:
            cv.fillConvexPoly(canvas, cv.convexHull(points[group]), 0)
        return cv.distanceTransform(canvas, cv.DIST_L2, 5) <= max(1., radius*d)

    oval = np.zeros(shape, np.uint8)
    cv.fillPoly(oval, [points[_M643_OVAL]], 1)
    oval[[0,-1],:] = 0
    oval[:,[0,-1]] = 0
    return dict(brows=padded(_M643_BROWS, .085),
                eyes=padded(_M643_EYES, .135),
                irises=padded(([468,469,470,471,472], [473,474,475,476,477]), .045),
                nose=padded((_M643_NOSE,), .075),
                lips=padded((_M643_LIPS,), .095),
                boundary=cv.distanceTransform(oval, cv.DIST_L2, 5) <= .105*d)


def mesh_regions(roi, p, meta):
    """Return 478 xy points and forbidden regions, or None on unreliable evidence."""
    import jaw_mesh
    log = meta['mesh'] = {'model': jaw_mesh.MODEL['local_file']}

    def reject(reason):
        log['reason'] = reason
        return None

    p = np.asarray(p, dtype=np.float64)
    h, w = roi.shape[:2]
    if p.shape != (68, 2) or not np.isfinite(p).all():
        return reject('invalid_pose')
    eyes = np.stack([p[36:42].mean(0), p[42:48].mean(0)])
    d = float(np.linalg.norm(eyes[1]-eyes[0]))
    if (d < 20 or np.linalg.norm(p[45]-p[36]) < .65*d or
            not 1.1*d < np.linalg.norm(p[16]-p[0]) < 3.8*d):
        return reject('degenerate_pose')
    weights = (jaw_mesh.MODELS/jaw_mesh.MODEL['local_file']).read_bytes()
    log['sha256'] = hashlib.sha256(weights).hexdigest()
    if log['sha256'] != jaw_mesh.MODEL['sha256']:
        raise ValueError('Unexpected face landmark weights')
    xy, logit, info = jaw_mesh.mesh(roi, p, weights)
    log['provider'] = info['provider']
    if log['provider'] != 'DmlExecutionProvider':
        raise RuntimeError('Verified GPU face mesh required')
    if not np.isfinite(logit) or logit <= 0:
        return reject('weak_presence')
    log['presence_logit'] = round(float(logit), 5)
    if xy.shape != (478, 2) or not np.isfinite(xy).all():
        return reject('invalid_mesh')
    detected = np.stack([xy[g].mean(0) for g in _M643_EYES] +
                        [xy[1], (xy[61]+xy[291])*.5, xy[152]])
    expected = np.vstack((eyes, p[30], (p[48]+p[54])*.5, p[8]))
    errors = np.linalg.norm(detected - expected, axis=1)/d
    log['anchor_errors_eye_units'] = errors.round(5).tolist()
    if (np.any(errors > [.27, .27, .35, .31, .44]) or
            (detected < 0).any() or (detected >= [w,h]).any()):
        return reject('pose_mismatch')
    area = abs(cv.contourArea(xy[_M643_OVAL].astype(np.float32)))
    if not 1.1*d*d < area < 9*d*d or (np.abs(xy) > 2*max(h,w)).any():
        return reject('invalid_oval')
    regions = _m643_masks((h,w), xy, d)
    log['areas'] = {key: int(mask.sum()) for key, mask in regions.items()}
    log['reason'] = 'verified'
    return xy, regions
