"""Central paths for the cv-retouch project layout."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
SCRIPTS = SRC / "scripts"
WEB = SRC / "web" / "review"
CONFIG = ROOT / "config"
DOCS = ROOT / "docs"
LOCAL = ROOT / "local"
ENV = LOCAL / "env"
MODELS = LOCAL / "models"
INPUTS = LOCAL / "inputs"
PROJECTS = LOCAL / "projects"
ANALYSIS = LOCAL / "analysis"
PROCESSED = LOCAL / "processed"
CACHE = LOCAL / "cache"
CHECKS = LOCAL / "checks"
