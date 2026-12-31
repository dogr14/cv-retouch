"""Local sRGB CV facade. Public edits return independent arrays."""
from pathlib import Path
import inspect
import sys

from ._version import __version__ as __version__

# Legacy kernels import siblings by their unqualified names.
_scripts = str(Path(__file__).resolve().parents[1] / "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

from . import project
from .maintenance import cleanup
from .grading import grade, looks
from ._cube import filters
from .matching import match
from .arrays import load, save, preview, compare, mask, frequency, apply, warp, landmarks, segment

_api = {fn.__name__: fn for fn in
        (load, save, preview, compare, mask, frequency, apply, grade, looks, filters, match, warp,
         landmarks, segment, cleanup)}
_api.update({"project." + name: getattr(project, name) for name in ("create", "open", "step", "keep")})


def tools():
    """List available functions and one-line descriptions."""
    return {key: inspect.getdoc(fn).splitlines()[0] for key, fn in _api.items()}


def describe(name):
    """Return signature, units and limitations for a public function."""
    fn = _api[name]
    info = {"name": name, "signature": str(inspect.signature(fn)), "doc": inspect.getdoc(fn)}
    if name == "grade":
        import color_ops
        from ._cube import descriptions
        info["steps"] = color_ops.describe()
        info["filters"] = descriptions()
    return info


def help(name):
    info = describe(name)
    print(name + info["signature"], info["doc"], sep="\n")
