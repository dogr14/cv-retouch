"""Rebuild M6.6.4 and apply the local color plan inside the restricted runner."""
STRENGTHS = {'light': .42, 'balanced': .73, 'strong': 1.}


def run(source, path, key):
    cv.setNumThreads(1)
    doc, ref, image, view, original, base, w, _, edge, spots = load_inputs(source, path, key)
    with np.load(doc['files']['relief']['path']) as data:
        reserved = (data['eyes'] > 0) | (data['folds'] > 0)
        extra = np.rint(.73*data['lift']).astype('i2')
    with np.load(doc['files']['sculpt']['path']) as data:
        sculpt = np.rint(.73*data['delta']).astype('i2')
    for shift, label in [(extra, 'relief_hash'), (sculpt, 'baseline_hash')]:
        if shift.shape != w.shape:
            raise ValueError('Invalid brightness layer')
        base[..., :3] = base[..., :3].astype('i2')+shift[..., None]
        view[:] = base
        if pixel_hash(image) != doc[label]:
            raise ValueError('Reconstructed pixels differ from upstream '+label)
    plan, stats = chroma665(original, base, w, edge, spots, reserved, ref['eye_px'])
    if plan[(w <= 0) | reserved | (spots > 0)].any():
        raise ValueError('Color change outside approved skin')
    np.savez_compressed('color.npz', plan=plan)
    report = dict(version='M6.6.5', round=doc['round'], subject=doc['subject'],
                  baseline_hash=doc['baseline_hash'], color=stats,
                  plan_hash=digest(Path('color.npz')), levels={})
    for level, factor in STRENGTHS.items():
        shift = shift665(plan, factor)
        changed = (shift != 0).any(2)
        rgb = base[..., :3].astype('i2')+shift
        if (np.abs(shift).max() > 6 or np.abs(rgb-original[..., :3]).max() > 14
                or (rgb[changed] >= 255).any() or (rgb[changed] <= 0).any()
                or (base[..., 3:][changed] != 255).any()):
            raise ValueError('Color render exceeds permitted range')
        view[..., :3] = rgb
        if changed.any():
            cz.save(image, 'portrait_'+level+'.png')
        report['levels'][level] = dict(changed=int(changed.sum()), pixel_hash=pixel_hash(image))
    with Path('report.json').open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
