"""Verify the editable install against the current checkout before running CI."""
from importlib.metadata import version
from pathlib import Path

import changzhao


def main():
    expected = Path(__file__).resolve().parents[1] / "src" / "changzhao" / "__init__.py"
    if Path(changzhao.__file__).resolve() != expected.resolve():
        raise SystemExit("SDK import resolved to a different checkout")
    installed = version("changzhao")
    if installed != changzhao.__version__:
        raise SystemExit(f"SDK version mismatch: metadata={installed}, source={changzhao.__version__}")
    print(f"Verified changzhao {installed}")


if __name__ == "__main__":
    main()
