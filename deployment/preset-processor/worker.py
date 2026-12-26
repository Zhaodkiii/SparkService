"""Unified public/private ZIP resource worker; user photos never enter this process."""
from pathlib import Path
import sys

# Source checkout and standalone Docker image use the same import name.
if len(Path(__file__).resolve().parents) >= 3:
    source = Path(__file__).resolve().parents[2] / "products/travel"
    if source.is_dir():
        sys.path.insert(0, str(source))
from diary_presets.resource_worker import main

if __name__ == '__main__':
    main()
