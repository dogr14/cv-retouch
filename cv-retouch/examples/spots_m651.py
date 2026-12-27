"""Find small, isolated skin shadows. Scores rank evidence, not diagnoses."""
import cv2 as cv
import numpy as np


def _spot_shape(radius):
    pad = 2*radius
    yy, xx = np.mgrid[-pad:pad+1, -pad:pad+1]
    dist = np.hypot(xx, yy)/radius
    core = dist <= .72
    rim = (dist >= 1.42) & (dist <= 2)
    sectors = (np.arctan2(yy, xx)*4/np.pi).round().astype(int) % 8
    ring = tuple(rim & (sectors == i) for i in range(8))
    return core, rim, ring, dist


def _spot_evidence(window, geometry):
    core, rim, ring, dist = geometry
    y, cr, cb = cv.split(window)
    background = float(np.median(y[rim]))
    depth = background - float(np.median(y[core]))
    if not 3.2 <= depth <= 22:
        return
    # Strong marks, nearby highlights and colored decorations are ambiguous.
    if background-y.min() > 30 or y.max()-background > 21:
        return
    red = float(np.median(cr[core])-np.median(cr[rim]))
    blue = float(np.median(cb[core])-np.median(cb[rim]))
    if not -1.5 <= red <= 10 or abs(blue) > 6 or np.ptp(cr)>15 or np.ptp(cb)>13:
        return
    # A strand, fold or shadow edge usually continues into one side of the ring.
    weakest = min(float(np.median(y[s])) for s in ring) - (background-depth)
    if weakest < .24*depth or np.median(np.abs(y[rim]-background)) > .5*depth:
        return
    dark = y < background-.48*depth
    count, labels = cv.connectedComponents(dark.astype(np.uint8))
    center = labels[len(y)//2, len(y)//2]
    if count < 2 or not center:
        return
    blob = labels == center
    if (np.count_nonzero(blob & core)<.60*core.sum() or np.max(dist[blob])>=1.8
            or blob.sum()<5 or blob.sum()>4*core.sum()):
        return
    loc = np.transpose(np.nonzero(blob))
    minor, major = np.linalg.eigvalsh(np.cov(loc.T))
    if minor <= 0 or major > 3.1*minor:
        return
    # Require a warm shift as well as a compact, well-separated depression
    # to permit a local lift. Neutral texture can only be suggested for review.
    if red < .7 and (depth<5 or weakest<.4*depth):
        return
    score = min(1., .38*min(depth/10.,1.) + .35*min(max(red,0)/4.,1.)
                + .27*min(weakest/depth,1.))
    applied = bool(score>=.70 and 2.2<=red<=8.5 and abs(blue)<4.5
                   and depth>=6 and weakest>=.55*depth)
    return dict(score=round(score,4),applied=applied,depth=round(depth,3),
                red_shift=round(red,3),isolation=round(weakest/depth,3)), blob


def spot_correction(rgb, weight, d, meta):
    """Return an unfeathered luminance lift and review map in patch coordinates."""
    if (rgb.ndim!=3 or rgb.shape[2]!=3 or rgb.dtype!=np.uint8
            or weight.shape!=rgb.shape[:2] or not weight.size or weight.dtype.kind!='f'
            or not np.isfinite(weight).all() or weight.min()<0 or weight.max()>1
            or not np.isfinite(d) or d<=0):
        raise ValueError('Expected uint8 RGB, float support in [0,1], positive eye spacing')
    delta = np.zeros_like(weight,dtype=np.float32)
    confidence = np.zeros_like(delta)
    points = []
    info = meta['spots'] = dict(method='compact_ring',regions=0,applied=0,pixels=0,
                                max_lift=0.,radii_px=[],points=points)
    ox,oy,width,height = cv.boundingRect((weight>.15).astype(np.uint8))
    if min(width,height)<9:
        return delta,confidence
    box = np.s_[oy:oy+height,ox:ox+width]
    # All measurements and both output fields fit inside supported skin.
    skin = weight[box]
    region = np.pad((skin>.15).astype(np.uint8),1)
    clearance = cv.distanceTransform(region,cv.DIST_C,3)[1:-1,1:-1]
    color = cv.cvtColor(rgb[box].astype('f'),cv.COLOR_RGB2YCrCb)
    y = color[:,:,0]
    candidates = []
    radii = {max(2,round(s*d)) for s in (.011,.017,.026,.038)}
    if len(radii)==1:
        radii.add(3)
    for r in sorted(radii):
        pad = 2*r
        if 2*pad+1>min(width,height):
            continue
        info['radii_px'].append(r)
        geometry = _spot_shape(r)
        broad = cv.boxFilter(y,-1,(2*pad+1,)*2)
        fine = cv.GaussianBlur(y,(2*r+1,)*2,max(.75,.45*r))
        peaks = np.where(clearance>pad, broad-fine, 0)
        kernel = np.ones((2*r+1,)*2,np.uint8)
        ys,xs = np.nonzero((peaks>=2.5) & (peaks==cv.dilate(peaks,kernel)))
        # Bound work even for very large, highly textured crops.
        order = np.argsort(-peaks[ys,xs],kind='stable')[:192]
        for i in order:
            x0,y0 = int(xs[i]),int(ys[i])
            sl = np.s_[y0-pad:y0+pad+1,x0-pad:x0+pad+1]
            match = _spot_evidence(color[sl],geometry)
            if match is None:
                continue
            evidence,blob = match
            if skin[sl][blob].min()<.45:
                evidence['applied'] = False
            evidence.update(x=x0+ox,y=y0+oy,radius=r)
            candidates.append((evidence,blob))
    # Suppress duplicates across scales. Keep review-only windows separate
    # from any correction, even in the feather around a neighboring response.
    candidates.sort(key=lambda pair:pair[0]['score'],reverse=True)
    for point,blob in candidates:
        x,y0,r = point['x'],point['y'],point['radius']
        if any(max(abs(x-p['x']),abs(y0-p['y'])) <= 2*(r+p['radius']) for p in points):
            continue
        sl = np.s_[y0-2*r:y0+2*r+1,x-2*r:x+2*r+1]
        response = cv.GaussianBlur(blob.astype('f'),(2*r+1,)*2,max(.7,.33*r),
                                   borderType=cv.BORDER_CONSTANT)
        confidence[sl] = point['score']*response
        if point['applied']:
            delta[sl] = min(6.,.4*point['depth'])*response
        points.append(point)
        if len(points)==6:
            break
    info.update(regions=len(points),applied=sum(p['applied'] for p in points),
                pixels=int(np.count_nonzero(delta)),max_lift=round(float(delta.max()),4))
    return delta,confidence
