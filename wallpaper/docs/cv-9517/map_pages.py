"""Read the first-pass PDF and write TOC page numbers as JSON."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from pypdf import PdfReader

from build_concepts import TOC_ENTRIES


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def find_page(texts: list[str], key: str, start: int) -> int | None:
    needle = norm(key)
    for i in range(start, len(texts)):
        if needle in norm(texts[i]):
            return i + 1
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("page_map.json"))
    args = ap.parse_args()

    reader = PdfReader(str(args.pdf))
    texts = [page.extract_text() or "" for page in reader.pages]
    usage_index = None
    for i in range(2, len(texts)):
        if "如何使用本册" in norm(texts[i]):
            usage_index = i
            break
    if usage_index is None:
        raise SystemExit("Could not find the usage page")

    mapping: dict[str, str] = {}
    start = max(2, usage_index)
    for key, label in TOC_ENTRIES:
        if key == "如何使用本册":
            mapping[key] = str(usage_index + 1)
            continue
        page = find_page(texts, label, start + 1)
        if page is None:
            raise SystemExit(f"Could not find TOC key {key!r} after page {usage_index + 1}")
        mapping[key] = str(page)

    args.out.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(mapping, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
