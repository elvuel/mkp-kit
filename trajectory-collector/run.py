"""Start the trajectory-collector page server and the device bridge together.

Equivalent to running the two commands by hand:

    python trajectory-collector/device_bridge.py
    python -m http.server 8765 --directory trajectory-collector

Both children are killed when this script exits or sees Ctrl-C.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE_PORT = 8765


def main() -> int:
    page = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(PAGE_PORT), "--directory", str(HERE)],
    )
    bridge = subprocess.Popen([sys.executable, str(HERE / "device_bridge.py")])

    print(f"page   http://127.0.0.1:{PAGE_PORT}/")
    print("bridge http://127.0.0.1:8787/  (Ctrl-C to stop both)")

    def shutdown(*_: object) -> None:
        for proc in (page, bridge):
            if proc.poll() is None:
                proc.terminate()

    try:
        page.wait()
        bridge.wait()
    except KeyboardInterrupt:
        shutdown()
    finally:
        shutdown()
        for proc in (page, bridge):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())