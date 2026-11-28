import sys
from pathlib import Path

# Make tools/ importable as top-level packages, the same way `python tools/manage.py` does.
TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
