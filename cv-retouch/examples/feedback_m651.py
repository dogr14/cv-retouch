"""Summarize verified M6.5 or M6.5.1 review labels, without changing preferences."""
import argparse
from collections import defaultdict
import hashlib
import json
from math import sqrt
from pathlib import Path
import re


LEVELS = ('light', 'balanced', 'strong')
PREFERENCES = (*LEVELS, 'original', 'none')
RATINGS = ('natural', 'weak', 'strong', 'artifact', 'uncertain')
DECISIONS = ('correct_skip', 'false_reject', 'uncertain')
SPOTS = ('keep', 'soften', 'uncertain')
MIN_SOURCES = 8


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON key')
    return obj


def read(path):
    obj = json.loads(Path(path).read_text('utf-8-sig'), object_pairs_hook=unique_object)
    require(isinstance(obj, dict), 'Expected a JSON object')
    return obj


def identity(row):
    report = row['report']
    proof = hashlib.sha256(json.dumps(report, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return dict(round=row['round'], input_sha256=row['input_sha256'], group=row['group'],
                state=row['state'], chosen=report['chosen'], proof=proof)


def verify(row, label, version):
    expected = identity(row)
    fields = set(expected) | {'rating', 'preference', 'decision', 'note'}
    if version == 'M6.5.1':
        fields.add('spots')
    require(set(label) == fields, 'Unexpected or missing review fields')
    # Python considers True and 1 equal. Never let that alias a subject ID.
    require(all(type(label[k]) is type(v) and label[k] == v for k, v in expected.items()),
            'Review identity mismatch for ' + row['round'])
    rating = label['rating']
    require(isinstance(label['note'], str) and isinstance(rating, dict)
            and set(rating) == set(LEVELS)
            and all(r in (*RATINGS, None) for r in rating.values())
            and label['preference'] in (*PREFERENCES, None)
            and label['decision'] in (*DECISIONS, None), 'Invalid rating or preference')
    count = len(row['report']['spots']['points']) if (
        version == 'M6.5.1' and row['state'] == 'candidate') else 0
    marks = label.get('spots', [])
    require(isinstance(marks, list) and len(marks) == count
            and all(m in (*SPOTS, None) for m in marks), 'Invalid spot judgments')
    if row['state'] == 'candidate':
        require(label['decision'] is None, 'Skip decision on candidate')
    else:
        require(label['preference'] is None and all(r is None for r in rating.values()),
                'Candidate rating on skip')


def lower_bound(wins, total):
    """Lower endpoint of a two-sided 95% Wilson interval, used as a voting rule."""
    if not total:
        return None
    z = 1.96
    p = wins / total
    return (p + z*z/(2*total) - z*sqrt((p*(1-p) + z*z/(4*total))/total)) / (1+z*z/total)


def recommend(job: Path, labels: Path | None = None) -> dict:
    data = read(Path(job)/'work/evaluation.json')
    rows = data.get('rows')
    require(data.get('ok') is True and isinstance(rows, list) and rows, 'Missing successful audit')
    version = rows[0]['report']['version']
    require(version in ('M6.5', 'M6.5.1'), 'Unsupported audit version')
    indexed = {}
    for row in rows:
        name, report, state = row['round'], row['report'], row['state']
        require(isinstance(name, str) and name and name not in indexed
                and report['version'] == version and state == report['state']
                and (state == 'candidate' or state.startswith('skip_'))
                and re.fullmatch('[0-9a-f]{64}', row['input_sha256']), 'Inconsistent audit row')
        indexed[name] = row
    notes = {}
    if labels is not None:
        payload = read(labels)
        require(payload.get('version') == version and isinstance(payload.get('labels'), list)
                and len(payload['labels']) == len(rows), 'Review version or length mismatch')
        for label in payload['labels']:
            name = label.get('round') if isinstance(label, dict) else None
            require(isinstance(name, str) and name in indexed and name not in notes,
                    'Unknown or repeated round')
            verify(indexed[name], label, version)
            notes[name] = label

    # Ratings, decisions and spot counts are per observation. Only the default
    # recommendation groups preferences by the original image digest.
    by_source = defaultdict(list)
    ratings = {level:dict.fromkeys(RATINGS, 0) for level in LEVELS}
    spots = dict.fromkeys((*SPOTS, 'unrated'), 0)
    decisions = dict.fromkeys((*DECISIONS, 'unrated'), 0)
    excluded = dict(skipped_rows=0, no_preference_rows=0, repeated_votes=0, conflicting_sources=0)
    for name, row in indexed.items():
        label = notes.get(name, {})
        if row['state'] != 'candidate':
            decisions[label.get('decision') or 'unrated'] += 1
            excluded['skipped_rows'] += 1
            continue
        for level, value in label.get('rating', {}).items():
            if value is not None:
                ratings[level][value] += 1
        if version == 'M6.5.1':
            for index, _ in enumerate(row['report']['spots']['points']):
                mark = label['spots'][index] if label else None
                spots[mark or 'unrated'] += 1
        if label.get('preference') is None:
            excluded['no_preference_rows'] += 1
        else:
            by_source[row['input_sha256']].append(label['preference'])
    votes = dict.fromkeys(PREFERENCES, 0)
    for choices in by_source.values():
        excluded['repeated_votes'] += len(choices) - len(set(choices))
        if len(set(choices)) == 1:
            votes[choices[0]] += 1
        else:
            excluded['conflicting_sources'] += 1

    # Keep conflicting votes and explicit rejections in the denominator so
    # that excluding them cannot manufacture support for a stronger default.
    total = len(by_source)
    best = max(LEVELS, key=votes.get)
    lower = lower_bound(votes[best], total)
    default = 'balanced'
    if labels is None:
        status = 'no_labels'
    elif not total:
        status = 'no_preferences'
    elif total < MIN_SOURCES:
        status = 'insufficient'
    elif lower <= .5:
        status = 'inconclusive'
    else:
        status, default = 'recommended', best
    return dict(version=version, default=default, status=status, votes=votes,
                unique_sources=total, min_sources=MIN_SOURCES,
                best_strength_lower95=round(lower, 6) if lower is not None else None,
                ratings=ratings, spots=spots, decisions=decisions, excluded=excluded)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--labels', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(recommend(args.job, args.labels), indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
