"""Native face protection worker. Assemble with batch_m643.py before running."""
import sys
import json
from pathlib import Path
from PIL import Image
import hashlib
import cv2 as cv
import numpy as np
import changzhao as cz


def numbered_preview(small, subjects, chosen):
    preview = small[:, :, :3].copy()
    for hit in subjects:
        x, y, w, h = hit['native']
        color = (48, 237, 182) if hit['id'] == chosen else (255, 191, 72)
        cv.rectangle(preview, (x,y), (x+w-1,y+h-1), color, 2)
        position = (x, max(25, y-5))
        for line, width in [((12,18,21), 5), (color, 2)]:
            cv.putText(preview, str(hit['id']), position, cv.FONT_HERSHEY_SIMPLEX,
                       .85, line, width, cv.LINE_AA)
    cz.save(preview, 'subjects.png')


def other_faces(shape, preview_shape, box, subjects, chosen):
    x, y, r, b = box
    sx, sy = shape[1]/preview_shape[1], shape[0]/preview_shape[0]
    lock = np.zeros((b-y, r-x), bool)
    for hit in subjects:
        if hit['id'] == chosen:
            continue
        u,v,w,h = hit['lock_box']
        left = max(0, int(np.floor((u-.18*w)*sx))-x)
        top = max(0, int(np.floor((v-.18*h)*sy))-y)
        right = min(r-x, int(np.ceil((u+1.18*w)*sx))-x)
        bottom = min(b-y, int(np.ceil((v+1.18*h)*sy))-y)
        if right > left and bottom > top:
            lock[top:bottom, left:right] = True
    return lock


def parse_crop(frame, ox, oy, size, meta):
    scores, labels, info = cz.segment(frame, gpu='RTX 2060', scores=True)
    meta.setdefault('parsers', []).append(info['provider'])
    if not np.isfinite(scores).all():
        raise ValueError('Nonfinite segmentation')
    h, w = size
    def sample(channel):
        return cz.mask(channel.clip(0,1), like=frame)[oy:oy+h, ox:ox+w]
    foreign = [labels.index(k) for k in ('hair','clothes','background','accessories')]
    return sample(scores[..., labels.index('face_skin')]), sample(scores[..., foreign].sum(2))


def final_weights(base, weight, locks, d):
    safe = base & ~np.logical_or.reduce(list(locks.values()))
    _, label, stats, _ = cv.connectedComponentsWithStats(safe.astype(np.uint8))
    keep = stats[:, cv.CC_STAT_AREA] >= max(8, .01*d*d)
    keep[0] = False
    safe &= keep[label]
    feather = cv.distanceTransform(safe.astype(np.uint8), cv.DIST_L2, 5)
    return safe, np.minimum(weight, np.clip(feather / (.09*d), 0, 1))


def save_evidence(roi, out, regions, details, weight):
    rgb = roi[..., :3]
    overlay = rgb.copy()
    def paint(mask, color):
        overlay[mask] = np.rint(.46*rgb[mask]+.54*np.array(color)).astype('uint8')
    paint(np.logical_or.reduce([v for k,v in regions.items() if k != 'boundary']), (82,158,255))
    paint(np.logical_or.reduce(list(details.values())), (255,161,47))
    paint(weight > 0, (44,233,171))
    cz.save(overlay, 'guards.png')
    if out is None:
        return
    delta = np.minimum(255, cv.absdiff(rgb, out[..., :3]).astype('uint16')*16).astype('uint8')
    cz.save(np.hstack([cz.preview(q, size=370) for q in (rgb, overlay, out[..., :3])]), 'review.png')
    cz.save(np.hstack([rgb, overlay, out[..., :3], delta]), 'inspection.png')


def trial(src, selection):
    cv.setNumThreads(2)
    small = cz.load(src, small=True)
    meta = dict(source=Path(src).name, preview_wh=list(small.shape[1::-1]))
    hits = detect_gpu(small, meta)
    selected, subjects = choose_subject(hits, selection, meta)
    chosen = selected['id'] if selected else None
    meta['chosen'] = chosen
    numbered_preview(small, subjects, chosen)

    def done(state):
        if state != 'candidate':
            cz.save(cz.preview(small, size=480), 'preview.png')
        meta['state'] = state
        Path('report.json').write_text(json.dumps(meta, indent=2, allow_nan=False), 'utf8')
        print(state, chosen, flush=True)

    if selected is None:
        return done('skip_selection' if subjects else 'skip_detection')
    im = cz.load(src)
    turn = selected['turn']
    upright = np.rot90(im, turn)
    H,W = upright.shape[:2]
    ph,pw = np.rot90(small, turn).shape[:2]
    x,y,w,h = np.array(selected['box']) * [W/pw,H/ph,W/pw,H/ph]
    cx,cy = x+w/2,y+h/2

    def window(radius, below):
        return (max(0, round(cx-radius*w)), max(0, round(cy-radius*h)),
                min(W, round(cx+radius*w)), min(H, round(cy+below*h)))

    xa,ya,xb,yb = window(1.4,2.4)
    frame = np.ascontiguousarray(upright[ya:yb,xa:xb])
    if frame.shape[2] == 4 and not frame[...,3].any():
        return done('skip_transparent')
    (f,left,right,d), stats, ok = _pose_read(frame)
    meta.update(pose=stats, quarter_turn=turn)
    if not ok or stats['score'] < .60 or not supported_face(
            f, left, right, d, (x-xa,y-ya,w,h)):
        return done('skip_pose')
    a,b,c,e = window(.84,.94)
    roi = np.ascontiguousarray(upright[b:e,a:c])
    box = native_box(im.shape, turn, (a,b,c,e))
    meta['roi_xyxy'] = list(box)
    offset = np.array([xa-a,ya-b])
    points = f + offset
    if (points < 0).any() or (points >= [c-a,e-b]).any():
        return done('skip_partial')
    evidence = mesh_regions(roi, points, meta)
    if evidence is None:
        return done('skip_mesh')
    mesh, regions = evidence
    s1, f1 = parse_crop(frame,a-xa,b-ya,roi.shape[:2],meta)
    s2, f2 = parse_crop(roi,0,0,roi.shape[:2],meta)
    skin, foreign = np.minimum(s1,s2), np.maximum(f1,f2)
    uy,ux = np.indices(roi.shape[:2], dtype='f')
    axis = (right-left)/d
    center = (left+right)*.5 + offset
    side = np.abs((ux-center[0])*axis[0]+(uy-center[1])*axis[1])/d
    base, weight = skin_weights(roi, np.rint(points).astype(np.int32), d, skin, foreign, side, meta)
    details = detail_guards(roi, d, base, meta)
    others = np.rot90(other_faces(im.shape, small.shape, box, subjects, chosen), turn)
    locks = dict(**regions, **details, other_faces=others, non_skin=~base)
    safe, weight = final_weights(base, weight, locks, d)
    usable = int((weight > .35).sum())
    meta.update(usable=round(usable/d**2,4), protected_base=int((base & ~safe).sum()),
                masks={k:int(v.sum()) for k,v in locks.items()})
    np.savez_compressed('guards.npz', xy478=mesh, points68=points, weights=weight, **locks)
    if usable < .20*d*d:
        save_evidence(roi, None, regions, details, weight)
        return done('skip_mask')
    tone = float(np.median(cv.cvtColor(roi[...,:3],cv.COLOR_RGB2GRAY)[weight>.35]))
    ev = int(np.clip(round((197-tone)*.45),0,14))
    meta.update(median=tone,exposure_steps=ev)
    out = cz.frequency(roi,weight,low=.32,high=.09,scale=float(np.clip(d/290,.85,2.3)))
    out = cz.apply(out,weight,exposure=ev)
    blend = np.clip(weight*4,0,1)*np.clip((253-roi[:,:,0].astype('f'))/24,0,1)
    out = np.rint(roi+(out.astype('f')-roi)*blend[:,:,None]).astype('uint8')
    reason = check_output(roi,out,safe)
    if reason:
        return done(reason)
    save_evidence(roi, out, regions, details, weight)
    l,t,r,bottom = box
    allowed = np.zeros(im.shape[:2], dtype=np.uint8)
    allowed[t:bottom,l:r] = np.rot90(safe,-turn).astype('uint8')*255
    Image.fromarray(allowed).save('allowed.png')
    im[t:bottom,l:r] = np.rot90(out,-turn)
    delta = cv.absdiff(roi,out).max(axis=2)
    meta.update(changed=int((delta>0).sum()), max_delta=int(delta.max()),
                pixel_hash=hashlib.sha256(im).hexdigest())
    cz.save(im,'portrait.png')
    done('candidate')


if __name__ == '__main__':
    if len(sys.argv) not in (2,3):
        raise SystemExit('Expected source and optional subject id')
    trial(sys.argv[1], int(sys.argv[2]) if len(sys.argv)==3 else None)
