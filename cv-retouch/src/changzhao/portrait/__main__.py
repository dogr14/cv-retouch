"""Run, replay or explicitly approve a fixed or adaptive portrait trial."""
import argparse
from pathlib import Path

from .pipeline import read, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--input', dest='inputs', type=Path, nargs='+', default=[])
    group.add_argument('--previous', type=Path, help='M6.6.1, M6.7 or M6.8 project with verified protection')
    group.add_argument('--replay', type=Path, help='Repeat a verified trial')
    group.add_argument('--review', type=Path, help='Reviewed trial for one explicit approval')
    parser.add_argument('--subject', type=int)
    parser.add_argument('--row', type=int, help='1-based project row')
    strategy = parser.add_mutually_exclusive_group()
    strategy.add_argument('--recipe', type=Path)
    strategy.add_argument('--adaptive', action='store_true', help='M6.8 per-subject decisions')
    parser.add_argument('--inspect-neck', action='store_true', help='Preview only, no color transfer')
    approval = parser.add_mutually_exclusive_group()
    approval.add_argument('--confirm-neck', dest='neck', action='store_true')
    approval.add_argument('--confirm-spots', dest='spots', type=int, nargs='+')
    args = parser.parse_args()
    if args.recipe:
        args.recipe = read(args.recipe)
    try:
        run(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
