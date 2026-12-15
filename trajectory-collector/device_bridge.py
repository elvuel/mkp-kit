"""Local HTTP bridge that drives the real MKP device for trajectory-collector tests.

The browser page talks to this bridge over localhost HTTP. The bridge owns the
serial connection and turns synthesized m10 relative moves and button actions
into device commands, so a saved motion profile can steer the real cursor.

Only the standard library is imported at startup; the MKP Python SDK is loaded
lazily so the bridge can boot (and report health) before any device is attached.
"""

import argparse
import contextlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BUTTON_MASKS = (0, 1, 2, 3, 4, 8, 16)
MAX_BODY_BYTES = 4096
SEQ_MAX_STEPS = 96
SEQ_MAX_DELAY_MS = 2000
SEQ_MAX_TOTAL_MS = 15000


def load_sdk():
    """Import mkp_python.sdk, falling back to this repo's python/src tree."""
    try:
        import mkp_python.sdk as sdk

        return sdk
    except ImportError:
        pass
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_dir = os.path.join(repo_root, "python", "src")
    if os.path.isdir(src_dir) and src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    try:
        import mkp_python.sdk as sdk

        return sdk
    except ImportError as exc:
        raise RuntimeError(
            "mkp_python SDK not found; install it (pip install --no-deps python pyserial) "
            "or run the bridge from a checkout that contains python/src"
        ) from exc


class BridgeDevice:
    """Lazily opened MKP serial port plus m10 action helpers."""

    BUTTON_MASKS = BUTTON_MASKS

    def __init__(self, port_name=None, sdk=None):
        self._lock = threading.Lock()
        self._seq_lock = threading.Lock()
        self._seq_cancel = None
        self._sdk = sdk
        self._sf = None
        requested = (port_name or os.environ.get("MKP_SF_PORT") or "").strip()
        self._requested = requested

    @property
    def requested_port(self):
        return self._requested or "auto"

    def ensure(self):
        with self._lock:
            if self._sf is None:
                sdk = self._sdk or load_sdk()
                self._sdk = sdk
                name = self._requested or sdk.check_sf_serial_port()
                sf = sdk.new_sf_serial_port()
                sf.name = name
                sf.open()
                sf.reset_input_buffer()
                sf.start_read_loop()
                self._sf = sf
            return self._sf

    def health(self):
        try:
            sf = self.ensure()
            return {"ok": True, "port": sf.name, "open": True, "seq": True}
        except Exception as exc:  # reported to the browser as-is
            return {
                "ok": False,
                "port": self.requested_port,
                "open": False,
                "error": str(exc),
            }

    def move(self, x, y):
        x = int(x)
        y = int(y)
        if x == 0 and y == 0:
            raise ValueError("move requires a non-zero dx or dy")
        sdk = self._sdk or load_sdk()
        self._sdk = sdk
        opt = sdk.M10Option().with_async(True).set_x(int(x)).set_y(int(y))
        self.ensure().mouse10(opt)

    def button(self, mask):
        mask = int(mask)
        if mask not in self.BUTTON_MASKS:
            raise ValueError("unsupported button mask: %r" % (mask,))
        sdk = self._sdk or load_sdk()
        self._sdk = sdk
        self.ensure().mouse10(sdk.M10Option().with_async(True).set_button(mask))

    def move_sequence(self, steps):
        """Write one whole move as a single paced serial-command sequence.

        Each step's delayMs is the wait AFTER that step; the last step's wait
        is skipped. Steps are paced against wall-clock deadlines by this
        process, so per-step HTTP round-trips and browser timer jitter stay
        out of the profile's timing. A newer sequence cancels the previous one.
        """
        cleaned = _parse_steps({"steps": steps})
        sdk = self._sdk or load_sdk()
        self._sdk = sdk
        sf = self.ensure()
        waits = [s["delayMs"] for s in cleaned[:-1]]
        planned_ms = sum(waits)
        with self._seq_lock:
            if self._seq_cancel is not None:
                self._seq_cancel.set()
            cancel = threading.Event()
            self._seq_cancel = cancel
        sent = 0
        cancelled = False
        t0 = time.perf_counter()
        try:
            with _high_res_timer():
                for i, st in enumerate(cleaned):
                    if cancel.is_set():
                        cancelled = True
                        break
                    if st["x"] or st["y"]:
                        opt = sdk.M10Option().with_async(True).set_x(int(st["x"])).set_y(int(st["y"]))
                        sf.mouse10(opt)
                        sent += 1
                    if i < len(cleaned) - 1 and waits[i] > 0:
                        if not _sleep_paced(waits[i] / 1000.0, cancel):
                            cancelled = True
                            break
        finally:
            with self._seq_lock:
                if self._seq_cancel is cancel:
                    self._seq_cancel = None
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return {"sent": sent, "plannedMs": planned_ms, "elapsedMs": elapsed_ms, "cancelled": cancelled}

    def cancel_sequence(self):
        with self._seq_lock:
            if self._seq_cancel is not None:
                self._seq_cancel.set()

    def release(self):
        self.cancel_sequence()
        sdk = self._sdk or load_sdk()
        self._sdk = sdk
        sdk.mouse_release_all(self.ensure())

    def close(self):
        try:
            if self._sf is not None:
                sdk = self._sdk or load_sdk()
                sdk.mouse_release_all(self._sf)
        except Exception:
            pass
        try:
            if self._sf is not None:
                self._sf.close()
        except Exception:
            pass
        self._sf = None


def _as_int(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a number")
    return int(value)


@contextlib.contextmanager
def _high_res_timer():
    """Request a 1 ms Windows timer tick while pacing serial writes."""
    restore = None
    try:
        if sys.platform == "win32":
            import ctypes

            winmm = ctypes.windll.winmm
            if winmm.timeBeginPeriod(1) == 0:
                restore = winmm.timeEndPeriod
    except Exception:
        restore = None
    try:
        yield
    finally:
        if restore is not None:
            try:
                restore(1)
            except Exception:
                pass


def _sleep_paced(seconds, cancel):
    """Sleep up to `seconds`, returning False if cancelled early.

    Sleeps in coarse chunks that stop slightly before the deadline, then spins
    for the last couple of milliseconds so the next serial write lands close
    to its planned time despite coarse OS timer granularity.
    """
    end = time.perf_counter() + seconds
    while True:
        if cancel.is_set():
            return False
        remaining = end - time.perf_counter()
        if remaining <= 0.002:
            break
        time.sleep(min(remaining - 0.002, 0.02))
    while time.perf_counter() < end:
        if cancel.is_set():
            return False
    return True


def _parse_steps(data):
    """Validate an /m10-seq payload into a normalized step list."""
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps must be a non-empty array")
    if len(steps) > SEQ_MAX_STEPS:
        raise ValueError("too many steps (max %d)" % SEQ_MAX_STEPS)
    cleaned = []
    total = 0
    for st in steps:
        if not isinstance(st, dict):
            raise ValueError("each step must be an object")
        x = _as_int(st.get("x"))
        y = _as_int(st.get("y"))
        delay = _as_int(st.get("delayMs") or 0)
        if delay < 0 or delay > SEQ_MAX_DELAY_MS:
            raise ValueError("delayMs out of range (0-%d)" % SEQ_MAX_DELAY_MS)
        total += delay
        if total > SEQ_MAX_TOTAL_MS:
            raise ValueError("sequence too long (max %d ms)" % SEQ_MAX_TOTAL_MS)
        cleaned.append({"x": x, "y": y, "delayMs": delay})
    return cleaned


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "MKPBridge/1.0"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            result = self.server.device.health()
            self._json(200 if result.get("ok") else 503, result)
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def _read_json_body(self):
        """Read and parse the request body; returns (data, error)."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_BODY_BYTES:
            return None, "bad content length"
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return None, "invalid JSON"
        if not isinstance(data, dict):
            return None, "payload must be an object"
        return data, None

    def do_POST(self):
        if self.path not in ("/m10", "/m10-seq"):
            self._json(404, {"ok": False, "error": "not found"})
            return
        data, err = self._read_json_body()
        if err:
            self._json(400, {"ok": False, "error": err})
            return
        action = str(data.get("action") or "").strip().lower()
        try:
            if self.path == "/m10-seq":
                steps = _parse_steps(data)
                result = self.server.device.move_sequence(steps)
                payload = {"ok": True, "action": "m10-seq"}
                payload.update(result)
                self._json(200, payload)
                return
            if action == "move":
                self.server.device.move(_as_int(data.get("x")), _as_int(data.get("y")))
            elif action == "button":
                self.server.device.button(_as_int(data.get("button")))
            elif action == "release":
                self.server.device.release()
            else:
                self._json(400, {"ok": False, "error": "unknown action"})
                return
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            self._json(503, {"ok": False, "error": str(exc)})
            return
        self._json(200, {"ok": True, "action": action})

    def log_message(self, fmt, *args):
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="MKP device bridge for trajectory-collector")
    parser.add_argument("--http-port", type=int, default=8787, help="localhost HTTP port (default 8787)")
    parser.add_argument("--port", default=None, help="serial port name (default: auto-detect or MKP_SF_PORT)")
    args = parser.parse_args(argv)
    device = BridgeDevice(args.port)
    server = ThreadingHTTPServer(("127.0.0.1", args.http_port), BridgeHandler)
    server.daemon_threads = True
    server.device = device
    print(
        "MKP device bridge listening on http://127.0.0.1:%d (serial port: %s)"
        % (server.server_address[1], device.requested_port)
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        device.close()


if __name__ == "__main__":
    main()
