"""Restricted M6.6.4 rendering. load_inputs and pixel_hash come from M6.6.3."""
STRENGTHS = {'light': .42, 'balanced': .73, 'strong': 1.}


def render664(original, base, delta, strength):
    if (delta.shape != base.shape[:2] or not np.isfinite(delta).all()
            or np.max(np.abs(delta)) > 8 or not 0 < strength <= 1):
        raise ValueError('Invalid sculpt plan')
    shift = np.rint(delta*strength).astype(np.int16)
    rgb = base[..., :3].astype(np.int16)+shift[..., None]
    edited = shift != 0
    if ((base[..., 3:][edited] != 255).any() or np.abs(rgb-original[..., :3]).max() > 14
            or (rgb[edited] >= 255).any() or (rgb[edited] <= 0).any()):
        raise ValueError('Invalid render')
    result = base.copy()
    result[..., :3] = rgb
    return result, shift


def run(source, path, key):
    cv.setNumThreads(1)
    doc, ref, image, view, original, base, w, p, edge, spots = load_inputs(source, path, key)
    with np.load(doc['files']['relief']['path']) as data:
        extra = np.rint(.73*data['lift']).astype(np.int16)
        reserved = (data['eyes'] > 0) | (data['folds'] > 0)
    if extra.min() < 0 or extra.max() > 7 or extra[~reserved].any():
        raise ValueError('Invalid relief layer')
    base[..., :3] = base[..., :3].astype(np.int16)+extra[..., None]
    view[:] = base
    if pixel_hash(image) != doc['baseline_hash']:
        raise ValueError('Reconstruction differs from audited M6.6.3')
    delta, regions, stats = sculpt(original, base, w, p, ref['eye_px'], edge, spots, reserved)
    if delta[(w <= 0) | reserved | (spots > 0) | (regions == 0)].any():
        raise ValueError('Correction exceeds approved support')
    np.savez_compressed('sculpt.npz', delta=delta, regions=regions)
    report = dict(version='M6.6.4', round=doc['round'], subject=doc['subject'],
                  baseline_hash=doc['baseline_hash'], lighting=stats, levels={})
    for level, strength in STRENGTHS.items():
        result, shift = render664(original, base, delta, strength)
        view[:] = result
        if shift.any():
            cz.save(image, 'portrait_'+level+'.png')
        report['levels'][level] = dict(dodge=int((shift > 0).sum()), burn=int((shift < 0).sum()),
                                      pixel_hash=pixel_hash(image))
    with Path('report.json').open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
