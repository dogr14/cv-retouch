"""M6.8 deterministic photo measurements. Never transfer approvals or edit source pixels."""
import cv2 as cv
import numpy as np

import changzhao as cz
from .audit import read, require
from .recipe import STEPS, validate_recipe

POLICY = 'M6.8.0'
ANCHOR_LIMITS = (.27, .27, .35, .31, .44)


def measure(face, weights, points, ref):
    """Use only editable opaque skin for color, texture and light estimates."""
    require(face.dtype == np.uint8 and face.ndim == 3 and face.shape[2] in (3, 4)
            and weights.shape == face.shape[:2] and np.isfinite(weights).all()
            and weights.min() >= 0 and weights.max() <= 1 and points.shape == (68, 2)
            and np.isfinite(points).all(), 'Bad adaptive inputs')
    core = (weights > .35) & (face[..., 3:] == 255).all(2)
    left, right = points[36:42].mean(0), points[42:48].mean(0)
    distance = float(np.linalg.norm(right-left))
    require(distance >= 25 and abs(distance-ref['pose']['eye_px']) < .01 and core.any(),
            'Inconsistent face measurements')
    y, x = np.nonzero(core)
    rgb = face[..., :3].astype('f')
    lum = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY)
    sample = lum[core]
    q10, q50, q90, q97 = np.percentile(sample, (10, 50, 90, 97))
    # Normalized blur prevents a locked strand or highlight from increasing the residual.
    sigma = float(np.clip(distance*.005, .8, 2.2))
    mask = core.astype('f')
    mass = cv.GaussianBlur(mask, (0,0), sigma)
    surface = cv.GaussianBlur(lum*mask, (0,0), sigma)/np.maximum(mass, 1e-6)
    texture = np.percentile(np.abs(sample-surface[core]), 75)
    chroma = rgb[core, :2]-rgb[core, 1:]
    radius = np.linalg.norm(chroma-np.median(chroma, axis=0), axis=1)
    axis = (right-left)/distance
    cx, cy = (left+right)/2
    horizontal = (x-cx)*axis[0]+(y-cy)*axis[1]
    a, b = horizontal < -.15*distance, horizontal > .15*distance
    bilateral = min(a.sum(), b.sum()) >= max(32, .08*len(x))
    dy = dc = None
    if bilateral:
        dy = round(float(np.median(sample[b])-np.median(sample[a])), 2)
        dc = round(float(np.linalg.norm(np.median(chroma[b], 0)-np.median(chroma[a], 0))), 2)
    subject, = [s for s in ref['subjects'] if s['id'] == ref['chosen']]
    mesh = ref['mesh']
    errors = np.array(mesh['anchor_errors_eye_units'])
    require(mesh['reason'] == 'verified' and errors.shape == (5,) and np.isfinite(errors).all()
            and errors.min() >= 0 and subject['eligible'], 'Missing verified subject')
    data = dict(eye_px=distance, usable=len(x)/distance**2, detector=subject['score'],
                pose=ref['pose']['score'], presence=mesh['presence_logit'],
                anchor_ratio=float(np.max(errors/ANCHOR_LIMITS)), y10=q10, y50=q50, y90=q90,
                y97=q97, texture=texture, color_spread=np.percentile(radius, 90),
                pigment_ratio=ref['masks']['pigment']/max(1, ref['detail_cues']['skin_pixels']))
    require(all(np.isfinite(v) for v in data.values()) and 0 <= data['detector'] <= 1
            and 0 <= data['pose'] <= 1, 'Invalid adaptive evidence')
    return dict({k: round(float(v), 4) for k,v in data.items()}, side_y=dy, side_color=dc)


def analyze(source, folder):
    ref = read(folder/'report.json')
    if ref['state'].startswith('skip_'):
        return None
    require(ref['state'] == 'candidate', 'Unexpected protection state')
    image = cz.load(source)
    x, y, r, b = ref['roi_xyxy']
    turn = ref['quarter_turn']
    require(0 <= x < r <= image.shape[1] and 0 <= y < b <= image.shape[0]
            and turn in (-1,0,1,2), 'Invalid adaptive crop')
    face = np.rot90(image[y:b, x:r], turn)
    with np.load(folder/'guards.npz') as pack:
        w = pack['weights']
        require(not w[np.logical_or.reduce([pack[k] for k in ref['masks']])].any(),
                'Hard guard overlaps skin')
        return measure(face, w, pack['points68'], ref)


def decide(m, state='candidate'):
    """Choose one bounded recipe and give a separate explanation for every step."""
    steps, reasons = {}, {}

    def set_step(name, level, reason):
        steps[name], reasons[name] = level, reason

    def finish(action, reason):
        if not steps:
            for name in STEPS:
                set_step(name, 'off', reason)
        recipe = validate_recipe(dict(version='M6.7', steps=steps))
        return dict(policy=POLICY, action=action, reason=reason, measurements=m,
                    recipe=recipe, reasons=reasons)

    if state.startswith('skip_'):
        return finish('skip', {
            'skip_pose':'姿态不可靠', 'skip_mask':'可用皮肤不足',
            'skip_selection':'未能确定人物', 'skip_detection':'未检出可用人脸',
            'skip_mesh':'关键点未通过校验'
        }.get(state, '上游未通过保护检查'))
    require(state == 'candidate' and m is not None, 'No candidate measurements')
    if (m['detector'] < .84 or m['pose'] < .85 or m['anchor_ratio'] >= .90
            or m['presence'] < 2 or m['usable'] < .22):
        return finish('review', '定位或可用皮肤接近下限，保留原片待复核')
    d, y, texture = m['eye_px'], m['y50'], m['texture']
    span = m['y90']-m['y10']
    if m['y90'] < 60 or m['y10'] > 225:
        return finish('review', '曝光超出试修范围，先复核原片')
    if d < 55 or (d < 65 and y >= 180):
        return finish('keep', '眼距过小或小脸已亮，保留原片')
    if y >= 210 and texture < .55:
        return finish('keep', '皮肤已亮且纹理很弱，保留原片')

    uncertain = (m['detector'] < .87 or m['pose'] < .90 or m['anchor_ratio'] >= .75
                 or m['presence'] < 5 or m['usable'] < .26)
    limited = uncertain or d < 80
    bright = y >= 200 or m['y97'] >= 225
    smooth = texture < .55
    makeup = m['pigment_ratio'] >= .05 or m['color_spread'] >= 12
    mixed = m['side_color'] is not None and m['side_color'] >= 10
    directional = m['side_y'] is not None and abs(m['side_y']) >= 18
    dim = y < 170 and m['y90'] < 205
    flags = [name for name, test in (
        ('小脸', d < 80), ('定位余量小', uncertain), ('亮部余量小', bright),
        ('纹理弱', smooth), ('妆色或色差明显', makeup), ('两侧色差大', mixed),
        ('两侧亮度差大', directional), ('双侧取样不足', m['side_y'] is None),
        ('中间调偏暗', dim)) if test]

    if smooth or limited:
        set_step('skin', 'off', '细节起伏很小' if smooth else '小脸或定位余量小，减少细节处理')
    elif makeup or bright or texture >= 1.8:
        set_step('skin', 'light', '保护妆色、亮面或清晰纹理')
    else:
        set_step('skin', 'balanced', '皮肤有可辨纹理，保留结构保护')

    if d >= 160 or bright or y >= 185 or mixed:
        set_step('recovery', 'off', '超出小脸范围' if d >= 160 else '亮度足够或两侧色差大')
    else:
        set_step('recovery', 'balanced' if dim and not limited else 'light',
                 '仅恢复小脸可用阴影，受眼距与定位余量限制')

    if bright or limited or smooth:
        set_step('relief', 'off', '亮部余量小或局部细节证据不足')
    elif dim and not makeup and not mixed:
        set_step('relief', 'balanced', '中间调偏暗，按局部凹陷证据淡化')
    else:
        set_step('relief', 'light', '轻量处理并保留眼妆')

    if span < 16 or bright or mixed:
        set_step('sculpt', 'off', '光影跨度小、亮部余量小或两侧色差大')
    elif limited or smooth or span < 32 or m['side_y'] is None:
        set_step('sculpt', 'light', '双侧支持或明暗证据有限，降低塑形力度')
    else:
        set_step('sculpt', 'balanced', '已有明暗层次，沿现有光向塑形')

    if makeup or mixed:
        set_step('color', 'off', '疑似妆色或混合光，保留原色')
    elif limited or bright or smooth or m['side_color'] is None or m['color_spread'] < 6:
        set_step('color', 'off', '色差或可比皮肤证据不足')
    else:
        set_step('color', 'light', '两侧颜色相近，仅尝试减轻局部偏色')

    if bright or smooth:
        set_step('finish', 'off', '亮部余量小或皮肤已平滑')
    elif limited or mixed or y >= 185:
        set_step('finish', 'light', '限制小脸、亮面或复杂光照的提亮幅度')
    elif dim and span >= 40 and not makeup and m['y10'] >= 90:
        set_step('finish', 'strong', '中间调偏暗且光影跨度大，保留深阴影和高光限制')
    else:
        set_step('finish', 'balanced', '中间调有余量，按现有光影提亮')
    if all(v == 'off' for v in steps.values()):
        return finish('keep', '未发现有足够依据的处理步骤')
    return finish('trial', '、'.join(flags) or '常规曝光与纹理')
