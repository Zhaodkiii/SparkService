"""Read-only process status for the shared admin task dashboard."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pid_for(name):
    if name != 'preset_processor':
        return None
    try:
        return int((ROOT / 'run/preset_processor.pid').read_text().strip())
    except (OSError, ValueError):
        return None


def owned(pid):
    if not pid or pid <= 1:
        return False
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True)
    return result.returncode == 0 and str(ROOT) in result.stdout and 'run_preset_processor' in result.stdout
