"""Unit tests for the trajectory-collector MKP device bridge.

Runs without hardware: the HTTP layer is exercised against a duck-typed fake
device, and BridgeDevice is exercised against a fake SDK.
"""

import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import device_bridge  # noqa: E402


class FakeDevice:
    BUTTON_MASKS = (0, 1, 2, 3, 4, 8, 16)

    def __init__(self, health_ok=True):
        self.health_ok = health_ok
        self.calls = []
        self.fail_with = None

    def _maybe_fail(self):
        if self.fail_with is not None:
            raise self.fail_with

    def health(self):
        if self.health_ok:
            return {"ok": True, "port": "COM_TEST", "open": True, "seq": True}
        return {"ok": False, "port": "auto", "open": False, "error": "no device"}

    def move(self, x, y):
        self._maybe_fail()
        if x == 0 and y == 0:
            raise ValueError("move requires a non-zero dx or dy")
        self.calls.append(("move", x, y))

    def move_sequence(self, steps):
        self._maybe_fail()
        if not isinstance(steps, list) or not steps:
            raise ValueError("steps must be a non-empty array")
        self.raw_steps = list(steps)
        self.calls.append(
            ("seq", tuple((int(s["x"]), int(s["y"]), int(s.get("delayMs") or 0)) for s in steps))
        )
        delays = [int(s.get("delayMs") or 0) for s in steps]
        return {
            "sent": len(steps),
            "plannedMs": sum(delays[:-1]),
            "elapsedMs": 1,
            "cancelled": False,
        }

    def button(self, mask):
        self._maybe_fail()
        if mask not in self.BUTTON_MASKS:
            raise ValueError("unsupported button mask")
        self.calls.append(("button", mask))

    def release(self):
        self._maybe_fail()
        self.calls.append(("release",))


class FakeM10Option:
    def __init__(self):
        self.async_mode = None
        self.x = None
        self.y = None
        self.button = None

    def with_async(self, value):
        self.async_mode = value
        return self

    def set_x(self, value):
        self.x = value
        return self

    def set_y(self, value):
        self.y = value
        return self

    def set_button(self, value):
        self.button = value
        return self


class FakeSerial:
    def __init__(self):
        self.name = None
        self.opened = False
        self.moves = []
        self.buttons = []
        self.closed = False

    def open(self):
        self.opened = True

    def reset_input_buffer(self):
        pass

    def start_read_loop(self):
        pass

    def mouse10(self, opt):
        if opt.x or opt.y:
            self.moves.append((opt.x, opt.y))
        if opt.button is not None:
            self.buttons.append(opt.button)

    def close(self):
        self.closed = True


class FakeSdk:
    M10Option = FakeM10Option

    def __init__(self, detect_fails=False):
        self.detect_fails = detect_fails
        self.serial = FakeSerial()
        self.releases = 0

    def check_sf_serial_port(self):
        if self.detect_fails:
            raise RuntimeError("failed to auto-detect SF serial port")
        return "COM_FAKE"

    def new_sf_serial_port(self):
        return self.serial

    def mouse_release_all(self, sfport, opt=None):
        self.releases += 1


def _serve(device):
    server = ThreadingHTTPServer(("127.0.0.1", 0), device_bridge.BridgeHandler)
    server.daemon_threads = True
    server.device = device
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _url(server, path):
    return "http://127.0.0.1:%d%s" % (server.server_address[1], path)


def _request(server, method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(_url(server, path), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read().decode("utf-8")), dict(res.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8")), dict(exc.headers)


class HttpApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.device = FakeDevice()
        cls.server = _serve(cls.device)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.device.calls = []
        self.device.fail_with = None
        self.device.health_ok = True

    def test_health_ok(self):
        status, data, headers = _request(self.server, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["port"], "COM_TEST")
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")

    def test_health_fail_returns_503(self):
        self.device.health_ok = False
        status, data, _ = _request(self.server, "GET", "/health")
        self.assertEqual(status, 503)
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_move_ok(self):
        status, data, _ = _request(self.server, "POST", "/m10", {"action": "move", "x": 5, "y": -3})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(self.device.calls, [("move", 5, -3)])

    def test_move_zero_rejected(self):
        status, data, _ = _request(self.server, "POST", "/m10", {"action": "move", "x": 0, "y": 0})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        self.assertEqual(self.device.calls, [])

    def test_move_bad_type_rejected(self):
        status, _, _ = _request(self.server, "POST", "/m10", {"action": "move", "x": "abc", "y": 1})
        self.assertEqual(status, 400)

    def test_button_ok(self):
        status, _, _ = _request(self.server, "POST", "/m10", {"action": "button", "button": 1})
        self.assertEqual(status, 200)
        self.assertEqual(self.device.calls, [("button", 1)])

    def test_button_bad_mask_rejected(self):
        status, data, _ = _request(self.server, "POST", "/m10", {"action": "button", "button": 7})
        self.assertEqual(status, 400)
        self.assertIn("button mask", data["error"])

    def test_release_ok(self):
        status, _, _ = _request(self.server, "POST", "/m10", {"action": "release"})
        self.assertEqual(status, 200)
        self.assertEqual(self.device.calls, [("release",)])

    def test_m10_seq_ok(self):
        steps = [{"x": 5, "y": 0, "delayMs": 10}, {"x": 0, "y": 5, "delayMs": 10}]
        status, data, _ = _request(self.server, "POST", "/m10-seq", {"steps": steps})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "m10-seq")
        self.assertEqual(data["sent"], 2)
        self.assertEqual(data["plannedMs"], 10)
        self.assertFalse(data["cancelled"])
        self.assertEqual(self.device.calls, [("seq", ((5, 0, 10), (0, 5, 10)))])

    def test_m10_seq_validation_rejected(self):
        step = {"x": 1, "y": 0, "delayMs": 10}
        bad_payloads = [
            {},
            {"steps": []},
            {"steps": "nope"},
            {"steps": [step] * 97},
            {"steps": [{"x": 1, "y": 0, "delayMs": -1}]},
            {"steps": [{"x": 1, "y": 0, "delayMs": 5000}]},
            {"steps": [{"x": "1", "y": 0}]},
            {"steps": [{"x": 1}]},
            {"steps": [{"x": 1, "y": 0, "delayMs": 400}] * 40},
        ]
        for payload in bad_payloads:
            status, data, _ = _request(self.server, "POST", "/m10-seq", payload)
            self.assertEqual(status, 400, payload)
            self.assertFalse(data["ok"], payload)
        self.assertEqual(self.device.calls, [])

    def test_unknown_action_rejected(self):
        status, _, _ = _request(self.server, "POST", "/m10", {"action": "spin"})
        self.assertEqual(status, 400)

    def test_bad_json_rejected(self):
        req = urllib.request.Request(
            _url(self.server, "/m10"), data=b"{not json", headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            urllib.request.urlopen(req)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_not_found(self):
        status, _, _ = _request(self.server, "GET", "/nope")
        self.assertEqual(status, 404)
        status, _, _ = _request(self.server, "POST", "/nope", {"action": "release"})
        self.assertEqual(status, 404)

    def test_device_exception_returns_503(self):
        self.device.fail_with = RuntimeError("serial went away")
        status, data, _ = _request(self.server, "POST", "/m10", {"action": "move", "x": 1, "y": 0})
        self.assertEqual(status, 503)
        self.assertFalse(data["ok"])
        self.assertIn("serial went away", data["error"])

    def test_options_preflight(self):
        req = urllib.request.Request(_url(self.server, "/m10"), method="OPTIONS")
        with urllib.request.urlopen(req) as res:
            self.assertEqual(res.status, 204)
            self.assertEqual(res.headers.get("Access-Control-Allow-Methods"), "GET, POST, OPTIONS")


    def test_sequence_coerces_float_steps_to_int(self):
        # The page sends float step coordinates; the device only accepts integer
        # m10 arguments, so the bridge must coerce before writing.
        status, data, _ = _request(
            self.server,
            "POST",
            "/m10-seq",
            {"steps": [{"x": 100.0, "y": -50.0, "delayMs": 40}, {"x": 25.5, "y": 0.0, "delayMs": 0}]},
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        raw = self.device.raw_steps
        self.assertEqual(len(raw), 2)
        for st in raw:
            self.assertIsInstance(st["x"], int)
            self.assertIsInstance(st["y"], int)
        self.assertEqual((raw[0]["x"], raw[0]["y"]), (100, -50))



class BridgeDeviceTest(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get("MKP_SF_PORT")

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("MKP_SF_PORT", None)
        else:
            os.environ["MKP_SF_PORT"] = self._saved

    def test_explicit_port_used(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        os.environ.pop("MKP_SF_PORT", None)
        health = device.health()
        self.assertTrue(health["ok"])
        self.assertEqual(health["port"], "COM_X")
        self.assertTrue(sdk.serial.opened)
        self.assertEqual(sdk.serial.name, "COM_X")

    def test_auto_detect_when_no_port(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice(None, sdk=sdk)
        os.environ.pop("MKP_SF_PORT", None)
        self.assertEqual(device.requested_port, "auto")
        health = device.health()
        self.assertTrue(health["ok"])
        self.assertEqual(sdk.serial.name, "COM_FAKE")

    def test_env_port_override(self):
        sdk = FakeSdk()
        os.environ["MKP_SF_PORT"] = "COM_ENV"
        device = device_bridge.BridgeDevice(None, sdk=sdk)
        self.assertEqual(device.requested_port, "COM_ENV")
        device.health()
        self.assertEqual(sdk.serial.name, "COM_ENV")

    def test_move_builds_async_option(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        device.move(12, -5)
        self.assertEqual(sdk.serial.moves, [(12, -5)])

    def test_move_zero_raises(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        with self.assertRaises(ValueError):
            device.move(0, 0)

    def test_move_single_axis(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        device.move(0, 7)
        self.assertEqual(sdk.serial.moves, [(0, 7)])
        device.move(7, 0)
        self.assertEqual(sdk.serial.moves, [(0, 7), (7, 0)])

    def test_button_validates_mask(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        device.button(1)
        self.assertEqual(sdk.serial.buttons, [1])
        with self.assertRaises(ValueError):
            device.button(7)

    def test_release_and_close(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        device.health()
        device.release()
        self.assertEqual(sdk.releases, 1)
        device.close()
        self.assertTrue(sdk.serial.closed)
        self.assertEqual(sdk.releases, 2)

    def test_move_sequence_writes_in_order_and_skips_zeros(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        result = device.move_sequence(
            [
                {"x": 1, "y": 2, "delayMs": 10},
                {"x": 0, "y": 0, "delayMs": 0},
                {"x": 3, "y": 0, "delayMs": 10},
            ]
        )
        self.assertEqual(sdk.serial.moves, [(1, 2), (3, 0)])
        self.assertEqual(result["sent"], 2)
        self.assertEqual(result["plannedMs"], 10)
        self.assertFalse(result["cancelled"])

    def test_move_sequence_paces_against_deadlines(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        wall0 = time.perf_counter()
        result = device.move_sequence([{"x": 1, "y": 0, "delayMs": 60} for _ in range(4)])
        wall = time.perf_counter() - wall0
        self.assertEqual(result["sent"], 4)
        self.assertEqual(result["plannedMs"], 180)
        self.assertFalse(result["cancelled"])
        self.assertGreaterEqual(result["elapsedMs"], 150)
        self.assertGreaterEqual(wall, 0.15)
        self.assertLess(wall, 3.0)
        self.assertEqual(len(sdk.serial.moves), 4)

    def test_move_sequence_cancel_stops_early(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        result = {}

        def run():
            result.update(device.move_sequence([{"x": 1, "y": 0, "delayMs": 100} for _ in range(30)]))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        time.sleep(0.25)
        device.cancel_sequence()
        thread.join(3.0)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result["cancelled"])
        self.assertLess(result["sent"], 30)

    def test_release_cancels_running_sequence(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        result = {}

        def run():
            result.update(device.move_sequence([{"x": 1, "y": 0, "delayMs": 100} for _ in range(30)]))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        time.sleep(0.25)
        device.release()
        thread.join(3.0)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result["cancelled"])
        self.assertGreaterEqual(sdk.releases, 1)

    def test_move_sequence_empty_rejected(self):
        sdk = FakeSdk()
        device = device_bridge.BridgeDevice("COM_X", sdk=sdk)
        with self.assertRaises(ValueError):
            device.move_sequence([])

    def test_health_error_when_detect_fails(self):
        sdk = FakeSdk(detect_fails=True)
        device = device_bridge.BridgeDevice(None, sdk=sdk)
        os.environ.pop("MKP_SF_PORT", None)
        health = device.health()
        self.assertFalse(health["ok"])
        self.assertIn("auto-detect", health["error"])


if __name__ == "__main__":
    unittest.main()