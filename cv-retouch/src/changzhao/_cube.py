"""Local display-referred RGB .cube data. No plugins, downloads or persistent cache."""
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from project_paths import CONFIG


_DATA = CONFIG / "luts/latent"
_MAX_BYTES = 32 * 1024 * 1024


def _catalog():
    return json.loads((_DATA / "manifest.json").read_text(encoding="utf8"))["filters"]


def filters():
    """Return editable, SHA-256 pinned recipes for grade(a, **filters()[name]).
    Call cz.describe("grade")["filters"] for names and intended use. Override
    recipe["lut_strength"] in 0..1 to adjust the filter independently.
    """
    return {name: dict(lut=name, lut_strength=row["strength"], lut_sha256=row["sha256"])
            for name, row in _catalog().items()}


def descriptions():
    return {name: row["description"] for name, row in _catalog().items()}


@dataclass(frozen=True)
class _Cube:
    size: int
    low: np.ndarray
    high: np.ndarray
    table: np.ndarray

    def sample(self, rgb):
        """Tetrahedral interpolation on N x 3 normalized RGB. Red varies fastest."""
        n = self.size
        # Retain decimal domain precision until after normalization. Rounding
        # 0.2 and 0.6 to float32 first can map 102/255 below the midpoint.
        pos = np.clip(rgb, self.low, self.high)
        pos -= self.low
        pos /= self.high - self.low
        pos = pos.astype(np.float32, copy=False)
        pos *= n - 1
        lower = np.minimum(pos.astype(np.int32), n - 2)
        pos -= lower
        stride = np.array([1, n, n*n], np.int32)
        start = lower @ stride
        end = start + (1 + n + n*n)
        # Walk the cube diagonal in descending order of the three fractions.
        order = np.argsort(pos, axis=1)
        small, mid, large = np.take_along_axis(pos, order, axis=1).T
        first = start + stride[order[:, 2]]
        second = end - stride[order[:, 0]]
        out = self.table[start] * (1 - large[:, None])
        out += self.table[first] * (large - mid)[:, None]
        out += self.table[second] * (mid - small)[:, None]
        out += self.table[end] * small[:, None]
        return np.clip(out, 0, 1, out=out)


def _parse(raw):
    stream = io.StringIO(raw.decode("utf-8-sig"), newline=None)
    fields = {}
    while True:
        offset = stream.tell()
        line = stream.readline()
        if not line:
            raise ValueError("Missing .cube data")
        parts = line.partition("#")[0].split()
        if not parts:
            continue
        key, *values = parts
        if key[0] in "+-.0123456789":
            stream.seek(offset)
            break
        if key in fields:
            raise ValueError(f"Duplicate .cube header {key}")
        if key == "TITLE":
            fields[key] = " ".join(values)
        elif key == "LUT_3D_SIZE" and len(values) == 1:
            fields[key] = int(values[0])
        elif key in ("DOMAIN_MIN", "DOMAIN_MAX") and len(values) == 3:
            fields[key] = np.asarray(values, dtype=np.float64)
        elif key == "LUT_3D_INPUT_RANGE" and len(values) == 2:
            fields[key] = [np.full(3, float(v)) for v in values]
        else:
            raise ValueError(f"Unsupported or malformed .cube header {key}")

    n = fields.get("LUT_3D_SIZE", 0)
    if not 2 <= n <= 65:
        raise ValueError("Expected LUT_3D_SIZE 2..65")
    if "LUT_3D_INPUT_RANGE" in fields:
        if "DOMAIN_MIN" in fields or "DOMAIN_MAX" in fields:
            raise ValueError("Conflicting .cube input domains")
        low, high = fields["LUT_3D_INPUT_RANGE"]
    else:
        low = fields.get("DOMAIN_MIN", np.zeros(3, np.float32))
        high = fields.get("DOMAIN_MAX", np.ones(3, np.float32))
    with np.errstate(over="ignore", invalid="ignore"):
        valid = np.all(low < high) and np.isfinite(high-low).all()
    if not valid:
        raise ValueError("Invalid .cube input domain")
    table = np.loadtxt(stream, dtype=np.float32, ndmin=2, max_rows=n**3+1)
    if table.shape != (n**3, 3) or not np.isfinite(table).all():
        raise ValueError(f"Expected {n**3} finite RGB triples in .cube")
    return _Cube(n, low, high, table)


def load_cube(lut, expected, strength):
    if not isinstance(lut, (str, Path)):
        raise ValueError("lut must be a filter name or a local .cube file")
    if expected is not None and not isinstance(expected, str):
        raise ValueError("lut_sha256 must be a hex string")
    name = str(lut)
    entry = _catalog().get(name)
    if entry is not None:
        with gzip.open(_DATA / (entry["file"] + ".gz"), "rb") as f:
            raw = f.read(_MAX_BYTES + 1)
    else:
        path = Path(name)
        if (path.suffix.lower() != ".cube" or "://" in name
                or name.startswith(("//", "\\\\")) or not path.is_file()):
            raise ValueError("Unknown filter or missing local .cube file. See cz.filters().")
        name = str(path.resolve())
        with path.open("rb") as f:
            raw = f.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("The .cube file exceeds 32 MiB")
    digest = hashlib.sha256(raw).hexdigest()
    if (entry and digest != entry["sha256"]) or (expected is not None and expected != digest):
        raise ValueError("LUT SHA-256 mismatch. Check the file and saved recipe.")
    return _parse(raw), dict(lut=name, lut_sha256=digest, lut_strength=strength)
