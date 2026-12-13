"""Tests for the MKP MCP server: P0 read-only, P1 recording, P2 writers, P3 delete,

and the P4 transfer, conversion and link tools.

Handler tests treat the tool implementations as plain functions. Contract tests
drive the server through an in-memory MCP client session so tool names,
descriptions, annotations, resources and state injection are validated on the
real protocol path.

No physical MKP device is required: every device-facing path uses the fakes
below, mirroring python/tests/test_server.py.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from mkp_python import server as http_server
from mkp_python.mcp_server import (
    ANNOTATION_KINDS,
    DESTRUCTIVE,
    MUTATE,
    READ_ONLY,
    RESOURCE_SPECS,
    TOOL_SPECS,
    spec_as_dict,
    tool_spec,
)
from mkp_python.mcp_server.handlers import (
    DEFAULT_MAX_NODES,
    KEY_ACTIONS,
    MAX_LIMITS,
    MOUSE_ACTIONS,
    REPLAY_WAIT_MAX_POLL_MS,
    REPLAY_WAIT_MAX_TIMEOUT_MS,
    REPLAY_WAIT_MIN_POLL_MS,
    StateConflictError,
    jsonable,
    replay_wait_clamp,
    replay_window_remaining,
    impl_alive,
    impl_cancel,
    impl_file_get,
    impl_file_put,
    impl_fs_clean,
    impl_fs_delete,
    impl_fs_list,
    impl_http_base,
    impl_json_to_log,
    impl_key,
    impl_log_dump,
    impl_log_info,
    impl_list_ports,
    impl_macro_list,
    impl_mouse,
    impl_record_delete,
    impl_record_start,
    impl_record_stop,
    impl_replay_start,
    impl_replay_status,
    impl_replay_wait,
    impl_sn,
    impl_wifi_auto,
    impl_wifi_join,
    impl_status,
    impl_version,
)
from mkp_python import models as mkp_models
from mkp_python.models import (
    AGetOption,
    AHTTPBase,
    AHTTPBaseOption,
    ActionDump,
    AJSON2LogOption,
    APutOption,
    FileNode,
    Heartbeat,
    JoinOption,
    LogInfo,
    WifiAutoOption,
    FileSystem,
    KpadOption,
    LogLength,
    LogOption,
    M10Option,
    MKPVersion,
    SN,
    SerialPortStatus,
    reset_kpad_pressed_caches,
)
from mkp_python.sdk import MKP_USB_PID, MKP_USB_VID, REDACTED_SECRET, DirectiveTimeoutError
from mkp_python.server import (
    APP_VERSION,
    AlogSession,
    APIState,
    MacroRecord,
    SERIAL_SYNC_TIMEOUT_GRACE_MS,
    Settings,
)

pytest.importorskip("mcp", reason="the MCP contract surface needs the optional mcp extra")

from mkp_python.mcp_server import server as mcp_server_module  # noqa: E402
from mkp_python.mcp_server._compat import MCPServer, callable_kwargs  # noqa: E402
from mkp_python.mcp_server.server import (  # noqa: E402
    DOCS_DIR_ENV,
    _directives_doc,
    _error_envelope,
    create_mcp_server,
    main,
)


class FakeSerialPort:
    """Stands in for SFSerialPort, recording everything the tools put on the wire.

    ``mouse10`` and ``keypad`` mirror the real port in the two ways the handlers
    depend on: the wire fragment is built before anything is sent (so an unknown
    key name fails here exactly as it fails on a device) and ``keypad`` commits
    the pressed-key cache after the frame, which is what makes the ``held_keys``
    reporting testable at all.
    """

    def __init__(self, port_open: bool = True) -> None:
        self.sync_output_enabled = True
        self.closed = False
        self.replay_calls: list[tuple[str, int]] = []
        self.mouse_calls: list[M10Option] = []
        self.keypad_calls: list[KpadOption] = []
        # Mirror of the real port's diagnostic-redaction registry: the tools are only
        # correct if a credential is registered for the call and released afterwards.
        self.registered_secrets: list[str] = []
        self.unregistered_secrets: list[str] = []
        self._secrets: dict[str, int] = {}
        self.status = SerialPortStatus(
            name="COM_TEST",
            port_open=port_open,
            read_closed=not port_open,
            read_loop_running=port_open,
            sync_output_enabled=True,
            sync_output_timeout_ms=10000,
            current_sync_directive="",
            sync_output_ignored=False,
            async_marked=False,
            last_read_at=None,
            last_read_error=None,
            last_read_error_at=None,
        )

    def snapshot_status(self) -> SerialPortStatus:
        return self.status

    def close(self) -> None:
        self.closed = True

    def start_replaying(self, log_name: str, delay: int) -> None:
        self.replay_calls.append((log_name, delay))

    def mouse10(self, opt: M10Option) -> None:
        opt.to_cli_fragment()
        self.mouse_calls.append(opt)

    def keypad(self, opt: KpadOption) -> None:
        opt.to_cli_fragment()
        self.keypad_calls.append(opt)
        opt.commit_state()

    def register_secret(self, *secrets: str) -> None:
        for secret in secrets:
            if secret:
                self.registered_secrets.append(secret)
                self._secrets[secret] = self._secrets.get(secret, 0) + 1

    def unregister_secret(self, *secrets: str) -> None:
        for secret in secrets:
            self.unregistered_secrets.append(secret)
            remaining = self._secrets.get(secret, 0) - 1
            if remaining > 0:
                self._secrets[secret] = remaining
            else:
                self._secrets.pop(secret, None)

    def redact(self, text: str) -> str:
        scrubbed = text or ""
        for secret in sorted(self._secrets, key=len, reverse=True):
            scrubbed = scrubbed.replace(secret, "[redacted]")
        return scrubbed


class FakeController:
    """Records what the tools send so directive order and payloads stay observable.

    ``*_error`` attributes make the next matching directive raise once and then
    recover, which is how a retry after a failure is exercised.
    """

    def __init__(self, sfport: FakeSerialPort) -> None:
        self.sfport = sfport
        self.list_dir_calls: list[tuple[str, float | None]] = []
        self.sync_timeouts: list[float | None] = []
        self.move_calls: list[tuple[int, int]] = []
        self.alog_calls: list[tuple[str, LogOption | None, float | None]] = []
        self.astop_calls: list[float | None] = []
        self.atime_calls: list[tuple[str, float | None]] = []
        self.cancel_calls: list[float | None] = []
        self.delete_calls: list[tuple[str, float | None]] = []
        self.clean_calls: list[tuple[str, float | None]] = []
        self.get_calls: list[tuple[AGetOption, float | None]] = []
        self.put_calls: list[tuple[APutOption, float | None]] = []
        self.dump_calls: list[tuple[str, float | None]] = []
        self.json2log_calls: list[tuple[AJSON2LogOption, float | None]] = []
        self.join_calls: list[tuple[JoinOption | None, float | None]] = []
        self.wifi_auto_calls: list[tuple[WifiAutoOption | None, float | None]] = []
        self.http_base_calls: list[tuple[AHTTPBaseOption | None, float | None]] = []
        self.alive_calls: list[float | None] = []
        self.inspect_calls: list[tuple[str, float | None]] = []
        # Assign an exception to make the next matching directive fail once.
        self.alog_error: Exception | None = None
        self.atime_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.clean_error: Exception | None = None
        self.transfer_error: Exception | None = None
        self.join_error: Exception | None = None
        self.filesystem = FileSystem(rootDir=None)

    def compose_log_fullpath(self, log_path: str) -> str:
        return f"/eMMC/applog/{log_path}.log"

    def move_cursor(self, x: int, y: int) -> None:
        self.move_calls.append((x, y))

    def alog(self, log_name: str, opt: LogOption | None = None, timeout: float | None = None) -> str:
        self.alog_calls.append((log_name, opt, timeout))
        if self.alog_error is not None:
            error, self.alog_error = self.alog_error, None
            raise error
        return "started"

    def astop(self, timeout: float | None = None) -> str:
        self.astop_calls.append(timeout)
        return "stopped"

    def atime(self, path: str, timeout: float | None = None) -> LogLength:
        self.atime_calls.append((path, timeout))
        if self.atime_error is not None:
            error, self.atime_error = self.atime_error, None
            raise error
        return LogLength(seconds=1, milsec=250)

    def cancel(self, timeout: float | None = None) -> dict[str, bool]:
        self.cancel_calls.append(timeout)
        return {"ok": True}

    def delete_file(self, path: str, timeout: float | None = None) -> str:
        self.delete_calls.append((path, timeout))
        if self.delete_error is not None:
            error, self.delete_error = self.delete_error, None
            raise error
        return "deleted"

    def clean_dir(self, path: str, timeout: float | None = None) -> str:
        self.clean_calls.append((path, timeout))
        if self.clean_error is not None:
            error, self.clean_error = self.clean_error, None
            raise error
        return "cleaned"

    # P4: the transfer, conversion and link directives. Each one records the option
    # object it received, because the point of most of these tools is what went on the
    # wire - and for the credential, what came back off it.
    def aupload_to_mkp(self, opt: AGetOption, timeout: float | None = None) -> str:
        self.get_calls.append((opt, timeout))
        if self.transfer_error is not None:
            error, self.transfer_error = self.transfer_error, None
            raise error
        return "GET status=200"

    def adownload_from_mkp(self, opt: APutOption, timeout: float | None = None) -> str:
        self.put_calls.append((opt, timeout))
        if self.transfer_error is not None:
            error, self.transfer_error = self.transfer_error, None
            raise error
        return "Upload OK"

    def adumj(self, log_path: str, timeout: float | None = None) -> ActionDump:
        self.dump_calls.append((log_path, timeout))
        return ActionDump(
            format="mkp-actions",
            version="1",
            meta={"width": 1920, "height": 1080, "startX": 0, "startY": 0},
            events=[{"t": 0, "type": "click"}, {"t": 120, "type": "move"}],
        )

    def ajson2log(self, opt: AJSON2LogOption, timeout: float | None = None) -> str:
        self.json2log_calls.append((opt, timeout))
        return "converted"

    def join(self, opt: JoinOption | None = None, timeout: float | None = None) -> str:
        self.join_calls.append((opt, timeout))
        if self.join_error is not None:
            error, self.join_error = self.join_error, None
            raise error
        return "connected"

    def wifi_auto(self, opt: WifiAutoOption | None = None, timeout: float | None = None) -> str:
        self.wifi_auto_calls.append((opt, timeout))
        return "on"

    def ahttpbase(self, opt: AHTTPBaseOption | None = None, timeout: float | None = None) -> AHTTPBase:
        self.http_base_calls.append((opt, timeout))
        return AHTTPBase(ahttpbase=opt.url if opt is not None else "http://127.0.0.1:8033")

    def alive(self, timeout: float | None = None) -> Heartbeat:
        self.alive_calls.append(timeout)
        return Heartbeat(timetamp=123456)

    def ainspect(self, path: str, timeout: float | None = None) -> LogInfo:
        self.inspect_calls.append((path, timeout))
        return LogInfo(seconds=1, milsec=250, width=1920, heigh=1080, stpos={"x": 1, "y": 2})

    def aversion(self, timeout: float | None = None) -> MKPVersion:
        self.sync_timeouts.append(timeout)
        return MKPVersion(uver="u-test", aver="a-test")

    def device_sn(self, timeout: float | None = None) -> SN:
        self.sync_timeouts.append(timeout)
        return SN(sn="SN-TEST-1")

    def list_dir(self, path: str, timeout: float | None = None) -> FileSystem:
        self.list_dir_calls.append((path, timeout))
        return self.filesystem


def make_settings(**overrides) -> Settings:
    data = {
        "mode": "release",
        "sf_port": "COM_TEST",
        "port": 8080,
        "jwt_secret": "0123456789abcdef0123456789abcdef",
        "user": "admin",
        "password": "admin123",
        "issuer": "mkp-python-mcp",
        "token_ttl_seconds": 86400,
        "mute_auth_in_debug": False,
        "database_url": "sqlite+pysqlite:///:memory:",
        "sync_directive_timeout_ms": 10000,
        "async_directive_timeout_ms": 3000,
        "db_timeout_ms": 5000,
        "replay_completion_grace_ms": 1500,
        "replay_minimum_duration_ms": 1000,
    }
    data.update(overrides)
    return Settings(**data)


def make_state(
    settings: Settings | None = None,
    *,
    port_open: bool = True,
    detach_port: bool = False,
    detach_db: bool = False,
) -> APIState:
    """Build an APIState that never touches real hardware.

    APIState creates a real serial port when sfport is None, so the "no device"
    variants detach the collaborators after construction instead.
    """
    settings = settings or make_settings()
    sfport = FakeSerialPort(port_open=port_open)
    ctrl = FakeController(sfport)
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    state = APIState(settings=settings, sfport=sfport, ctrl=ctrl, engine=engine, initialize_serial=False)
    if detach_port:
        state.sfport = None
        state.ctrl = None
    if detach_db:
        state.engine = None
    return state


def insert_record(
    state: APIState,
    unique_id: str,
    name: str = "demo",
    *,
    start_point_x: int = 11,
    start_point_y: int = 22,
    seconds: int = 1,
    milliseconds: int = 250,
    mkp_path: str | None = None,
) -> MacroRecord:
    record = MacroRecord(
        name=name,
        unique_id=unique_id,
        mkp_path=mkp_path if mkp_path is not None else f"/eMMC/applog/{unique_id}.log",
        start_point_x=start_point_x,
        start_point_y=start_point_y,
        screen_width=1920,
        screen_height=1080,
        os="windows",
        seconds=seconds,
        milliseconds=milliseconds,
    )
    with state.SessionLocal() as db:
        db.add(record)
        db.commit()
    return record


def tree(depth: int = 3, width: int = 2, prefix: str = "n") -> FileNode:
    """Balanced FileNode tree rooted at /eMMC/applog for bounding tests."""

    def build(name: str, level: int) -> FileNode:
        path = "/eMMC/applog/" + name
        if level <= 0:
            return FileNode(name=name, path=path, type="file", size=7)
        return FileNode(
            name=name,
            path=path,
            type="dir",
            size=0,
            contents=[build(f"{name}.{index}", level - 1) for index in range(width)],
        )

    return build(prefix, depth)

def _reset_replay_window(state: APIState) -> None:
    """Close a replay window a test opened, so its release timer cannot outlive it."""
    with state.replay_lock:
        state.reset_replay_state_locked()


def _pressed_caches() -> tuple[list[str], list[str]]:
    """Read the process-global pressed-key cache the SDK keeps in ``models``."""
    return list(mkp_models._pressed_mod_keys), list(mkp_models._pressed_keys)


@pytest.fixture(autouse=True)
def _clean_kpad_cache():
    """Held keys live in module globals, so no test may inherit another one's."""
    reset_kpad_pressed_caches()
    yield
    reset_kpad_pressed_caches()


def _fast_replay_state() -> APIState:
    """State with a replay window short enough that a wait test stays cheap."""
    return make_state(make_settings(replay_minimum_duration_ms=40, replay_completion_grace_ms=60))


def _sync_timeout(state: APIState) -> float:
    return (state.settings.sync_directive_timeout_ms + SERIAL_SYNC_TIMEOUT_GRACE_MS) / 1000.0


# ---------------------------------------------------------------------------
# Handler envelopes (no MCP client involved)
# ---------------------------------------------------------------------------
def test_status_envelope_mirrors_health() -> None:
    state = make_state()
    body = impl_status(state)
    assert body["ok"] is True
    assert body["directive"] == "status"
    assert body["status"] == "up"
    assert body["ready"] is True
    assert body["db_ready"] is True
    assert body["serial"]["name"] == "COM_TEST"
    assert body["alog"]["running"] is False
    assert body["replay"]["running"] is False
    assert body["replay"]["active"] is False


def test_jsonable_matches_the_http_encoder() -> None:
    """Timestamps must render exactly as FastAPI renders them."""
    from pydantic import TypeAdapter

    def http_json(value: object) -> object:
        """Encode like the HTTP surface does: pydantic over ``dict[str, object]``."""
        return json.loads(TypeAdapter(dict[str, object]).dump_json({"value": value}))["value"]

    aware = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    naive = datetime(2026, 1, 1, 12, 0)
    offset = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=8)))
    for value in (aware, naive, offset, date(2026, 1, 1), time(12, 30), [aware], {"k": aware}):
        # The HTTP endpoints are annotated ``dict[str, object]``, so FastAPI lets
        # pydantic do the JSON encoding; that is the format agents actually see.
        assert jsonable(value) == http_json(value), value


def test_status_degrades_when_port_is_closed() -> None:
    body = impl_status(make_state(port_open=False))
    assert body["ok"] is True
    assert body["status"] == "degraded"
    assert body["ready"] is False
    assert body["serial"]["port_open"] is False


def test_status_degrades_without_serial_handle() -> None:
    body = impl_status(make_state(detach_port=True))
    assert body["status"] == "degraded"
    assert body["serial"] is None
    assert body["ready"] is False


def test_version_envelope_splits_server_and_device() -> None:
    state = make_state()
    body = impl_version(state)
    assert body["directive"] == "version"
    assert body["mkp_server"] == APP_VERSION
    assert body["mkp_device"] == {"uver": "u-test", "aver": "a-test"}
    expected = (state.settings.sync_directive_timeout_ms + SERIAL_SYNC_TIMEOUT_GRACE_MS) / 1000.0
    assert state.ctrl.sync_timeouts == [expected]


def test_sn_envelope_reports_device_serial() -> None:
    assert impl_sn(make_state()) == {"ok": True, "directive": "sn", "sn": "SN-TEST-1"}


@pytest.mark.parametrize(
    "call",
    [
        impl_version,
        impl_sn,
        lambda st: impl_fs_list(st, "applog"),
        lambda st: impl_record_start(st, "demo"),
        impl_record_stop,
        impl_cancel,
    ],
    ids=["version", "sn", "fs_list", "record_start", "record_stop", "cancel"],
)
def test_device_tools_require_a_serial_handle(call) -> None:
    state = make_state(detach_port=True)
    with pytest.raises(RuntimeError, match="serial port is not initialized"):
        call(state)


def test_list_ports_reports_mkp_usb_identity() -> None:
    body = impl_list_ports()
    assert body["ok"] is True
    assert body["directive"] == "list_ports"
    assert body["mkp_usb_vid"] == MKP_USB_VID == "1A86"
    assert body["mkp_usb_pid"] == MKP_USB_PID == "55D3"
    assert body["count"] == len(body["ports"])
    assert all({"device", "description", "vid", "pid", "is_mkp"} <= set(port) for port in body["ports"])
    assert body["ports"] == sorted(body["ports"], key=lambda port: port["device"])


# ---------------------------------------------------------------------------
# Device filesystem: path expansion and output bounds
# ---------------------------------------------------------------------------
def test_fs_list_expands_relative_device_path() -> None:
    state = make_state()
    state.ctrl.filesystem = FileSystem(
        rootDir=FileNode(name="applog", path="/eMMC/applog/applog", type="dir", contents=[])
    )
    body = impl_fs_list(state, "applog")
    assert state.ctrl.list_dir_calls[0][0] == "/eMMC/applog/applog"
    assert body["directive"] == "list_dir"
    assert body["path"] == "/eMMC/applog/applog"
    assert body["count"] == 1
    assert body["truncated"] is False


def test_fs_list_keeps_absolute_path_and_handles_empty_root() -> None:
    state = make_state()
    body = impl_fs_list(state, "/eMMC/applog/sub")
    assert state.ctrl.list_dir_calls[0][0] == "/eMMC/applog/sub"
    assert body["rootDir"] is None
    assert body["count"] == 0
    assert body["truncated"] is False


def test_fs_list_applies_default_root_when_path_is_blank() -> None:
    state = make_state()
    impl_fs_list(state, "  ")
    assert state.ctrl.list_dir_calls[0][0] == "/eMMC/applog"


def test_fs_list_bounds_depth() -> None:
    state = make_state()
    state.ctrl.filesystem = FileSystem(rootDir=tree(depth=3, width=2))
    body = impl_fs_list(state, "applog", max_depth=1)
    assert body["count"] == 3
    assert body["truncated"] is True
    child = body["rootDir"]["contents"][0]
    assert child["contents"] == []
    assert child["contents_truncated"] is True


def test_fs_list_bounds_node_count() -> None:
    state = make_state()
    state.ctrl.filesystem = FileSystem(rootDir=tree(depth=3, width=2))
    body = impl_fs_list(state, "applog", max_nodes=1)
    assert body["max_nodes"] == 1
    assert body["count"] == 4
    assert body["truncated"] is True
    assert len(body["rootDir"]["contents"]) == 1


def test_fs_list_returns_whole_tree_when_unbounded() -> None:
    state = make_state()
    state.ctrl.filesystem = FileSystem(rootDir=tree(depth=3, width=2))
    bounded = impl_fs_list(state, "applog", max_depth=-1, max_nodes=DEFAULT_MAX_NODES)
    assert bounded["count"] == 15
    assert bounded["truncated"] is False


def test_fs_list_reuses_default_budget_for_non_positive_max_nodes() -> None:
    state = make_state()
    state.ctrl.filesystem = FileSystem(rootDir=tree(depth=2, width=2))
    body = impl_fs_list(state, "applog", max_nodes=0)
    assert body["max_nodes"] == DEFAULT_MAX_NODES
    assert body["count"] == 7


# ---------------------------------------------------------------------------
# Recorded macros: clamp and filter like GET /api/v1/directives/list
# ---------------------------------------------------------------------------
def test_macro_list_clamps_limits_to_server_range() -> None:
    state = make_state()
    for index in range(12):
        insert_record(state, f"rid-{index}")
    body = impl_macro_list(state, limits=100)
    assert body["directive"] == "list"
    assert body["limits"] == MAX_LIMITS
    assert body["count"] == MAX_LIMITS
    assert "name" not in body
    assert impl_macro_list(state, limits=0)["limits"] == 1


def test_macro_list_filters_by_name_substring() -> None:
    state = make_state()
    insert_record(state, "rid-1", name="alpha-run")
    insert_record(state, "rid-2", name="alpha-stop")
    insert_record(state, "rid-3", name="beta-run")
    body = impl_macro_list(state, limits=10, name="alpha")
    assert body["name"] == "alpha"
    assert body["count"] == 2
    assert all("alpha" in record["name"] for record in body["records"])


def test_macro_list_reports_missing_database() -> None:
    state = make_state(detach_db=True)
    with pytest.raises(RuntimeError, match="database is not initialized"):
        impl_macro_list(state)


# ---------------------------------------------------------------------------
# P1: recording lifecycle (alog / astop / acancel) against the shared state
# ---------------------------------------------------------------------------
def _async_timeout(state: APIState) -> float:
    return state.settings.async_directive_timeout_ms / 1000.0


def test_record_start_defaults_to_host_screen(monkeypatch) -> None:
    state = make_state()
    monkeypatch.setattr(http_server, "_screen_size", lambda: (2560, 1440))
    body = impl_record_start(state, "demo")
    assert body["ok"] is True
    assert body["directive"] == "alog"
    assert body["status"] == "started"
    assert body["log_name"] == "demo"
    assert len(body["id"]) == 20
    name, opt, timeout = state.ctrl.alog_calls[0]
    assert name == body["id"]
    assert (opt.width, opt.height, opt.stposx, opt.stposy) == (2560, 1440, 0, 0)
    expected = (state.settings.sync_directive_timeout_ms + SERIAL_SYNC_TIMEOUT_GRACE_MS) / 1000.0
    assert timeout == expected
    assert state.ctrl.move_calls == [(0, 0)]
    session = state.current_alog
    assert session.mkp_path == f"/eMMC/applog/{body['id']}.log"
    assert (session.screen_width, session.screen_height) == (2560, 1440)
    assert session.os
    snapshot = state.snapshot_alog_state()
    assert snapshot["running"] is True
    assert snapshot["started"] is True
    assert snapshot["current_id"] == body["id"]


def test_record_start_honours_explicit_geometry(monkeypatch) -> None:
    state = make_state()
    monkeypatch.setattr(http_server, "_screen_size", lambda: (1920, 1080))
    impl_record_start(state, "geo", width=800, height=600, start_x=12, start_y=34)
    _, opt, _ = state.ctrl.alog_calls[0]
    assert (opt.width, opt.height, opt.stposx, opt.stposy) == (800, 600, 12, 34)
    assert state.ctrl.move_calls == [(12, 34)]
    session = state.current_alog
    assert (session.screen_width, session.screen_height) == (800, 600)
    assert (session.start_point_x, session.start_point_y) == (12, 34)


def test_record_start_mixed_geometry_only_uses_both_when_complete(monkeypatch) -> None:
    # Mirrors the endpoint: a lone width is not enough, the screen wins.
    state = make_state()
    monkeypatch.setattr(http_server, "_screen_size", lambda: (1024, 768))
    impl_record_start(state, "partial", width=800)
    _, opt, _ = state.ctrl.alog_calls[0]
    assert (opt.width, opt.height) == (1024, 768)


def test_record_start_rejects_a_second_recording_as_conflict() -> None:
    state = make_state()
    impl_record_start(state, "first")
    with pytest.raises(StateConflictError, match="alog is already running"):
        impl_record_start(state, "second")
    assert len(state.ctrl.alog_calls) == 1
    # The rejected call must not take ownership of the guard or the session.
    assert state.current_alog.name == "first"


def test_record_start_releases_the_guard_when_the_device_fails() -> None:
    state = make_state()
    state.ctrl.alog_error = DirectiveTimeoutError("directive alog timeout after 10000ms")
    with pytest.raises(DirectiveTimeoutError):
        impl_record_start(state, "demo")
    assert state.snapshot_alog_state() == {"running": False, "started": False, "current_id": ""}
    assert state.current_alog is None
    # The guard is free again, so the next take works.
    assert impl_record_start(state, "retry")["ok"] is True


def test_record_stop_without_a_recording_sends_the_stop_only() -> None:
    state = make_state()
    body = impl_record_stop(state)
    assert body == {"ok": True, "directive": "astop", "status": "The stop command has been sent."}
    assert state.ctrl.astop_calls == [_async_timeout(state)]
    assert impl_macro_list(state)["count"] == 0


def test_record_stop_persists_a_started_take() -> None:
    state = make_state()
    started = impl_record_start(state, "take", width=100, height=200, start_x=3, start_y=4)
    body = impl_record_stop(state)
    assert body["ok"] is True
    assert body["id"] == started["id"]
    assert body["status"] == "stopped"
    assert body["persisted"] is True
    assert body["macro_record_id"] == 1
    assert state.ctrl.atime_calls == [(f"/eMMC/applog/{started['id']}.log", state.settings.db_timeout_ms / 1000.0)]
    record = impl_macro_list(state)["records"][0]
    assert record["unique_id"] == started["id"]
    assert record["name"] == "take"
    assert record["seconds"] == 1
    assert record["milliseconds"] == 250
    assert record["start_point_x"] == 3
    assert record["screen_width"] == 100
    assert record["mkp_path"] == f"/eMMC/applog/{started['id']}.log"
    assert state.snapshot_alog_state() == {"running": False, "started": False, "current_id": ""}


def test_record_stop_reports_an_unstarted_session() -> None:
    state = make_state()
    state.alog_running = True
    state.alog_started = False
    state.current_alog_id = "half"
    state.current_alog = AlogSession(
        name="demo",
        unique_id="half",
        mkp_path="/eMMC/applog/half.log",
        start_point_x=0,
        start_point_y=0,
        screen_width=1,
        screen_height=1,
        os="windows",
    )
    body = impl_record_stop(state)
    assert body["persisted"] is False
    assert body["persist_error"] == "alog session was not fully started"
    assert impl_macro_list(state)["count"] == 0


def test_record_stop_reports_a_missing_session() -> None:
    state = make_state()
    state.alog_running = True
    state.current_alog = None
    body = impl_record_stop(state)
    assert body["persisted"] is False
    assert body["persist_error"] == "missing alog session state"


def test_record_stop_reports_a_persistence_failure() -> None:
    state = make_state()
    impl_record_start(state, "demo")

    def broken_session_local():
        raise RuntimeError("database is locked")

    state.SessionLocal = broken_session_local
    body = impl_record_stop(state)
    # The device-side stop already happened, so the call itself still succeeds.
    assert body["ok"] is True
    assert body["status"] == "stopped"
    assert body["persisted"] is False
    assert "database is locked" in body["persist_error"]


def test_record_stop_persists_zero_length_when_atime_fails() -> None:
    state = make_state()
    impl_record_start(state, "demo")
    state.ctrl.atime_error = RuntimeError("no such file")
    body = impl_record_stop(state)
    assert body["persisted"] is True
    record = impl_macro_list(state)["records"][0]
    assert record["seconds"] == 0
    assert record["milliseconds"] == 0


def test_cancel_clears_the_replay_window_but_not_the_recording() -> None:
    state = make_state()
    impl_record_start(state, "demo")
    with state.replay_lock:
        state.replay_running = True
        state.current_replay_id = "replay-1"
    body = impl_cancel(state)
    assert body == {
        "ok": True,
        "directive": "acancel",
        "id": "replay-1",
        "was_running": True,
        "status": "cancel_sent",
    }
    assert state.ctrl.cancel_calls == [_async_timeout(state)]
    assert state.snapshot_replay_state()["running"] is False
    # acancel does not release the recording guard: a stop is still owed.
    assert state.snapshot_alog_state()["running"] is True
    assert impl_record_stop(state)["status"] == "stopped"


def test_replay_status_reports_the_window_without_sending_a_directive() -> None:
    state = make_state()
    body = impl_replay_status(state)
    assert body["ok"] is True
    assert body["directive"] == "replay_status"
    replay = body["replay"]
    assert replay["running"] is False
    assert replay["active"] is False
    assert "retry_after_seconds" not in replay
    assert state.ctrl.cancel_calls == []
    assert state.ctrl.astop_calls == []


def test_replay_status_serialises_datetimes_and_retry_after() -> None:
    state = make_state()
    now = datetime.now(UTC)
    with state.replay_lock:
        state.replay_running = True
        state.current_replay_id = "rid"
        state.replay_started_at = now
        state.replay_done_at = now + timedelta(seconds=2)
        state.replay_release_at = now + timedelta(seconds=90)
    body = impl_replay_status(state)
    # Datetimes must already be strings: MCP structured content is JSON.
    json.dumps(body)
    replay = body["replay"]
    assert isinstance(replay["started_at"], str)
    assert replay["started_at"].startswith(now.strftime("%Y-%m-%d"))
    assert replay["active"] is True
    # The shared snapshot rounds up: int(seconds) + 1, and a coarse host clock can
    # land exactly on the boundary, so only the one-second band is contractual.
    assert 89 <= replay["retry_after_seconds"] <= 91


# ---------------------------------------------------------------------------
# Failure envelope
# ---------------------------------------------------------------------------
def test_error_envelope_carries_error_type_notes_and_hint() -> None:
    exc = DirectiveTimeoutError("directive aversion timeout after 10000ms")
    exc.__notes__ = ["serial capture written to .tmp_artifacts/capture.log"]
    body = _error_envelope("mkp_version", exc)
    assert body["ok"] is False
    assert body["directive"] == "mkp_version"
    assert body["error_type"] == "DirectiveTimeoutError"
    assert "timeout" in body["error"]
    assert body["notes"] == ["serial capture written to .tmp_artifacts/capture.log"]
    assert "MKP_SYNC_DIRECTIVE_TIMEOUT_MS" in body["hint"]


def test_error_envelope_hints_closed_port_at_config() -> None:
    body = _error_envelope("mkp_status", RuntimeError("serial port is not open"))
    assert "MKP_SF_PORT" in body["hint"]
    assert "notes" not in body


def test_error_envelope_keeps_message_when_exception_has_none() -> None:
    body = _error_envelope("mkp_sn", ValueError())
    assert body["error"] == "ValueError"
    # Empty optional keys are omitted instead of being sent as empty strings.
    assert "hint" not in body
    assert "notes" not in body

# ---------------------------------------------------------------------------
# MCP contract: registration, annotations, resources, wire behaviour
#
# These run the real protocol in memory, so tool names, descriptions,
# annotations, resource URIs and state injection are validated the way an agent
# would see them.
# ---------------------------------------------------------------------------
_FLAG_NAMES = {
    "read_only": ("readOnlyHint", "read_only_hint"),
    "destructive": ("destructiveHint", "destructive_hint"),
    "idempotent": ("idempotentHint", "idempotent_hint"),
    "open_world": ("openWorldHint", "open_world_hint"),
}


def _flag(annotations: Any, field: str) -> Any:
    for alias in _FLAG_NAMES[field]:
        value = getattr(annotations, alias, None)
        if value is not None:
            return value
    raise AssertionError(f"annotations expose no variant of {field}")


def _resource_text(item: Any) -> str:
    """mcp 1.x returns content= on the direct API, text= on the wire type."""
    for attr in ("text", "content"):
        value = getattr(item, attr, None)
        if isinstance(value, str):
            return value
    raise AssertionError(f"unsupported resource payload {type(item).__name__}")


@pytest.fixture(scope="module")
def probe() -> dict[str, Any]:
    """One in-memory MCP session shared by the contract assertions."""
    from mcp.shared.memory import create_connected_server_and_client_session

    async def go() -> dict[str, Any]:
        state = make_state()
        app = create_mcp_server(settings=state.settings, state=state)
        async with create_connected_server_and_client_session(app) as session:
            tools = (await session.list_tools()).tools
            resources = (await session.list_resources()).resources
            contract = _resource_text((await session.read_resource("mkp://tools")).contents[0])
            status = await session.call_tool("mkp_status", {})
            version = await session.call_tool("mkp_version", {})
        return {
            "state": state,
            "app": app,
            "tools": {tool.name: tool for tool in tools},
            "resource_uris": sorted(str(resource.uri) for resource in resources),
            "contract": contract,
            "status": status,
            "version": version,
        }

    return asyncio.run(go())


def test_registered_tool_names_equal_spec_table(probe: dict[str, Any]) -> None:
    assert sorted(probe["tools"]) == sorted(spec.name for spec in TOOL_SPECS)
    assert len(probe["tools"]) == 26


def test_tool_titles_and_descriptions_equal_spec_table(probe: dict[str, Any]) -> None:
    for spec in TOOL_SPECS:
        tool = probe["tools"][spec.name]
        assert tool.title == spec.title
        assert tool.description == spec.description


def test_tool_input_schemas_match_declared_params(probe: dict[str, Any]) -> None:
    for spec in TOOL_SPECS:
        tool = probe["tools"][spec.name]
        schema = tool.inputSchema or {}
        assert sorted(schema.get("properties", {})) == sorted(param.name for param in spec.params)
        assert schema.get("required", []) == [param.name for param in spec.params if param.required]


# Mirrors spec/server._ANNOTATION_FLAGS so a kind cannot be redefined silently.
_EXPECTED_FLAGS = {
    READ_ONLY: {"read_only": True, "destructive": False, "idempotent": True},
    MUTATE: {"read_only": False, "destructive": False, "idempotent": False},
    DESTRUCTIVE: {"read_only": False, "destructive": True, "idempotent": False},
}


def test_annotations_follow_the_declared_kind(probe: dict[str, Any]) -> None:
    assert set(_EXPECTED_FLAGS) == set(ANNOTATION_KINDS)
    for spec in TOOL_SPECS:
        annotations = probe["tools"][spec.name].annotations
        assert annotations is not None, spec.name
        for field, expected in _EXPECTED_FLAGS[spec.annotation].items():
            assert _flag(annotations, field) is expected, (spec.name, field)
        assert _flag(annotations, "open_world") is spec.open_world, spec.name


def test_p0_stays_read_only_and_p1_adds_the_writers(probe: dict[str, Any]) -> None:
    p0 = [spec for spec in TOOL_SPECS if spec.phase == "P0"]
    assert p0 and all(spec.annotation == READ_ONLY for spec in p0)
    assert sorted(spec.name for spec in TOOL_SPECS if spec.phase == "P1") == [
        "mkp_cancel",
        "mkp_record_start",
        "mkp_record_stop",
        "mkp_replay_status",
    ]
    # P2 keeps the same discipline: only the two cleanup tools are advertised as
    # destructive, and the replay wait stays the pure state read it claims to be.
    p2 = [spec for spec in TOOL_SPECS if spec.phase == "P2"]
    assert sorted(spec.name for spec in p2) == [
        "mkp_fs_clean",
        "mkp_fs_delete",
        "mkp_key",
        "mkp_mouse",
        "mkp_replay_start",
        "mkp_replay_wait",
    ]
    assert {spec.name for spec in p2 if spec.annotation == DESTRUCTIVE} == {"mkp_fs_clean", "mkp_fs_delete"}
    assert {spec.name for spec in p2 if spec.annotation == READ_ONLY} == {"mkp_replay_wait"}
    # Anything that can change state must be advertised as reaching the device.
    assert all(spec.open_world for spec in TOOL_SPECS if spec.annotation != READ_ONLY)
    # P3 is a single tool: the record-store twin of mkp_fs_delete, so it borrows
    # the same destructive + open-world declaration.
    p3 = [spec for spec in TOOL_SPECS if spec.phase == "P3"]
    assert [spec.name for spec in p3] == ["mkp_record_delete"]
    assert all(spec.annotation == DESTRUCTIVE and spec.open_world for spec in p3)
    # P4 closes the surface. Transfers, conversions and the link group all reach the
    # device, so only the two info reads keep the read-only declaration.
    p4 = [spec for spec in TOOL_SPECS if spec.phase == "P4"]
    assert sorted(spec.name for spec in p4) == [
        "mkp_alive",
        "mkp_file_get",
        "mkp_file_put",
        "mkp_http_base",
        "mkp_json_to_log",
        "mkp_log_dump",
        "mkp_log_info",
        "mkp_wifi_auto",
        "mkp_wifi_join",
    ]
    assert {spec.name for spec in p4 if spec.annotation == READ_ONLY} == {
        "mkp_alive",
        "mkp_log_info",
    }
    assert all(spec.annotation != DESTRUCTIVE for spec in p4)


def test_server_advertises_contract_instructions(probe: dict[str, Any]) -> None:
    if "instructions" not in callable_kwargs(MCPServer.__init__, instructions="probe"):
        pytest.skip("this MCP SDK major does not accept server instructions")
    instructions = getattr(probe["app"], "instructions", "")
    assert "/eMMC/applog" in instructions
    assert "retry_after_seconds" in instructions


def test_resources_equal_spec_table(probe: dict[str, Any]) -> None:
    assert probe["resource_uris"] == sorted(spec.uri for spec in RESOURCE_SPECS)


def test_tools_resource_is_the_machine_readable_contract(probe: dict[str, Any]) -> None:
    assert json.loads(probe["contract"]) == spec_as_dict()


def test_status_tool_round_trip_uses_injected_state(probe: dict[str, Any]) -> None:
    result = probe["status"]
    assert result.isError is False
    body = result.structuredContent
    assert body["ok"] is True
    assert body["status"] == "up"
    assert body["serial"]["name"] == "COM_TEST"


def test_version_tool_round_trip_reports_device_versions(probe: dict[str, Any]) -> None:
    body = probe["version"].structuredContent
    assert body["mkp_device"] == {"uver": "u-test", "aver": "a-test"}
    assert body["mkp_server"] == APP_VERSION


def test_injected_state_survives_server_shutdown(probe: dict[str, Any]) -> None:
    # The server must not close a state it did not create; the HTTP server owns it.
    assert probe["state"].sfport.closed is False


def test_device_failures_stay_in_the_envelope() -> None:
    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state(detach_port=True)
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            return await session.call_tool("mkp_version", {})

    result = asyncio.run(go())
    assert result.isError is False, "failures are reported in-envelope, not as protocol errors"
    body = result.structuredContent
    assert body["ok"] is False
    assert body["directive"] == "mkp_version"
    assert body["error_type"] == "RuntimeError"
    assert "serial port is not initialized" in body["error"]


def test_recording_round_trip_through_the_protocol() -> None:
    """Start, conflict, status, stop, list, cancel over the real MCP session."""
    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state()
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            started = await session.call_tool("mkp_record_start", {"log_name": "wire"})
            conflict = await session.call_tool("mkp_record_start", {"log_name": "again"})
            status = await session.call_tool("mkp_status", {})
            stopped = await session.call_tool("mkp_record_stop", {})
            listed = await session.call_tool("mkp_macro_list", {})
            replay = await session.call_tool("mkp_replay_status", {})
            cancelled = await session.call_tool("mkp_cancel", {})
            return started, conflict, status, stopped, listed, replay, cancelled

    started, conflict, status, stopped, listed, replay, cancelled = asyncio.run(go())
    assert started.isError is False
    start_body = started.structuredContent
    assert start_body["status"] == "started"
    assert start_body["log_name"] == "wire"

    conflict_body = conflict.structuredContent
    assert conflict.isError is False
    assert conflict_body["ok"] is False
    assert conflict_body["error_type"] == "StateConflictError"
    assert conflict_body["directive"] == "mkp_record_start"

    assert status.structuredContent["alog"]["running"] is True
    assert status.structuredContent["alog"]["current_id"] == start_body["id"]

    stopped_body = stopped.structuredContent
    assert stopped_body["persisted"] is True
    assert stopped_body["id"] == start_body["id"]

    listed_body = listed.structuredContent
    assert listed_body["count"] == 1
    assert listed_body["records"][0]["unique_id"] == start_body["id"]

    assert replay.structuredContent["replay"]["running"] is False
    assert cancelled.structuredContent["status"] == "cancel_sent"


# ---------------------------------------------------------------------------
# mkp://directives document resolution
# ---------------------------------------------------------------------------
def test_directives_resource_reads_repository_reference() -> None:
    text = _directives_doc()
    repo_doc = Path(__file__).resolve().parents[2] / "directives.md"
    assert repo_doc.is_file()
    assert text == repo_doc.read_text(encoding="utf-8")
    assert "MKP Shared Command Reference" in text


def test_directives_resource_prefers_docs_dir_env(tmp_path, monkeypatch) -> None:
    (tmp_path / "directives.md").write_text("sentinel directives document", encoding="utf-8")
    monkeypatch.setenv(DOCS_DIR_ENV, str(tmp_path))
    assert _directives_doc() == "sentinel directives document"


def test_directives_resource_fallback_names_the_env_var(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(DOCS_DIR_ENV, str(tmp_path / "missing"))
    # Simulate an installed wheel: no AGENTS.md anywhere above the module.
    monkeypatch.setattr(mcp_server_module, "__file__", str(tmp_path / "site-packages" / "server.py"))
    text = _directives_doc()
    assert DOCS_DIR_ENV in text
    assert "directives.md" in text


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def test_print_spec_cli_matches_spec_table(capsys) -> None:
    main(["--print-spec"])
    printed = capsys.readouterr().out
    assert json.loads(printed) == spec_as_dict()


def test_spec_table_is_self_consistent() -> None:
    names = [spec.name for spec in TOOL_SPECS]
    assert len(names) == len(set(names))
    assert all(name.startswith("mkp_") for name in names)
    assert all(spec.phase in {"P0", "P1", "P2", "P3", "P4"} for spec in TOOL_SPECS)
    assert all(spec.annotation in ANNOTATION_KINDS for spec in TOOL_SPECS)
    assert all(spec.title for spec in TOOL_SPECS)
    assert tool_spec("mkp_status") is TOOL_SPECS[0]
    assert tool_spec("mkp_nope") is None
    for spec in TOOL_SPECS:
        assert spec.returns, spec.name


# ---------------------------------------------------------------------------
# P2: replay (aplay) and the replay wait
# ---------------------------------------------------------------------------
def test_replay_start_sends_aplay_and_opens_the_window() -> None:
    state = make_state()
    insert_record(state, "replay-me")
    body = impl_replay_start(state, "replay-me")
    assert body["ok"] is True
    assert body["directive"] == "aplay"
    assert body["id"] == "replay-me"
    assert body["status"] == "started"
    assert body["mkp_path"] == "/eMMC/applog/replay-me.log"
    assert state.sfport.replay_calls == [("/eMMC/applog/replay-me.log", -1)]
    # The host cursor is warped to the recording start point before aplay lands.
    assert state.ctrl.move_calls == [(11, 22)]
    snapshot = state.snapshot_replay_state()
    assert snapshot["running"] is True
    assert snapshot["active"] is True
    assert snapshot["current_id"] == "replay-me"
    assert body["estimated_done_at"].endswith("Z")
    assert body["release_after"].endswith("Z")
    assert body["release_after"] > body["estimated_done_at"]
    json.dumps(body)
    _reset_replay_window(state)


def test_replay_start_clamps_a_negative_start_point_like_the_endpoint() -> None:
    state = make_state()
    insert_record(state, "neg", start_point_x=-1, start_point_y=-1)
    impl_replay_start(state, "neg")
    assert state.ctrl.move_calls == [(0, 0)]
    _reset_replay_window(state)


def test_replay_start_reports_unknown_record_blank_id_and_missing_collaborators() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="record not found"):
        impl_replay_start(state, "nope")
    with pytest.raises(RuntimeError, match="missing record id"):
        impl_replay_start(state, "   ")
    assert state.sfport.replay_calls == []
    assert state.snapshot_replay_state()["running"] is False
    with pytest.raises(RuntimeError, match="database is not initialized"):
        impl_replay_start(make_state(detach_db=True), "any")
    with pytest.raises(RuntimeError, match="serial port is not initialized"):
        impl_replay_start(make_state(detach_port=True), "any")


def test_replay_start_rejects_a_second_replay_with_retry_hints() -> None:
    state = make_state()
    insert_record(state, "busy")
    impl_replay_start(state, "busy")
    with pytest.raises(StateConflictError, match="replay is already running") as raised:
        impl_replay_start(state, "busy")
    # These are the keys an HTTP 409 body carries; MCP has no status codes, so the
    # conflict exception itself has to hold them for the envelope.
    payload = raised.value.payload
    assert payload["retry_after_seconds"] >= 1
    assert isinstance(payload["estimated_done_at"], str)
    assert isinstance(payload["release_after"], str)
    assert len(state.sfport.replay_calls) == 1
    # The rejected call must not move the host cursor a second time.
    assert state.ctrl.move_calls == [(11, 22)]
    _reset_replay_window(state)


def test_replay_window_remaining_is_a_pure_state_read() -> None:
    state = make_state()
    assert replay_window_remaining(state) == (False, 0)
    insert_record(state, "win")
    impl_replay_start(state, "win")
    active, remaining_ms = replay_window_remaining(state)
    assert active is True
    assert remaining_ms > 0
    _reset_replay_window(state)
    assert replay_window_remaining(state) == (False, 0)
    # Still only the one aplay frame: polling never sends a directive.
    assert state.sfport.replay_calls == [("/eMMC/applog/win.log", -1)]


def test_replay_wait_reports_completion_when_nothing_blocks() -> None:
    state = make_state()
    body = impl_replay_wait(state, waited_ms=0, timed_out=False, timeout_ms=15_000, poll_ms=250)
    assert body["directive"] == "replay_wait"
    assert body["completed"] is True
    assert body["timed_out"] is False
    assert body["waited_ms"] == 0
    assert body["timeout_ms"] == 15_000
    assert body["poll_ms"] == 250
    assert body["replay"]["running"] is False
    json.dumps(body)


def test_replay_wait_timeout_is_a_normal_outcome_not_a_failure() -> None:
    state = make_state()
    insert_record(state, "long")
    impl_replay_start(state, "long")
    body = impl_replay_wait(state, waited_ms=1_000, timed_out=True, timeout_ms=1_000, poll_ms=250)
    assert body["ok"] is True
    assert body["completed"] is False
    assert body["timed_out"] is True
    assert body["replay"]["active"] is True
    assert body["replay"]["retry_after_seconds"] >= 1
    _reset_replay_window(state)


@pytest.mark.parametrize(
    ("timeout_ms", "poll_ms", "expected"),
    [
        (1_000, 100, (1_000, 100)),
        (-1, 1, (0, REPLAY_WAIT_MIN_POLL_MS)),
        (10**9, 10**9, (REPLAY_WAIT_MAX_TIMEOUT_MS, REPLAY_WAIT_MAX_POLL_MS)),
    ],
)
def test_replay_wait_budget_is_clamped(timeout_ms: int, poll_ms: int, expected: tuple[int, int]) -> None:
    assert replay_wait_clamp(timeout_ms, poll_ms) == expected


def test_error_envelope_carries_the_conflict_payload() -> None:
    exc = StateConflictError(
        "replay is already running",
        retry_after_seconds=7,
        estimated_done_at=datetime(2026, 1, 1, tzinfo=UTC),
        release_after=None,
    )
    body = _error_envelope("mkp_replay_start", exc)
    assert body["error_type"] == "StateConflictError"
    assert body["retry_after_seconds"] == 7
    # Conflict timestamps follow the same Z rule as success payloads.
    assert body["estimated_done_at"] == "2026-01-01T00:00:00Z"
    assert "release_after" not in body


# ---------------------------------------------------------------------------
# P2: destructive file cleanup
# ---------------------------------------------------------------------------
def test_fs_delete_expands_relative_path_and_echoes_the_target() -> None:
    state = make_state()
    body = impl_fs_delete(state, "take-one")
    assert body["directive"] == "delete_file"
    assert body["status"] == "deleted"
    assert body["path"] == "/eMMC/applog/take-one.log"
    assert state.ctrl.delete_calls == [("/eMMC/applog/take-one.log", _sync_timeout(state))]
    # The SDK composition is idempotent, so an absolute path survives untouched.
    assert impl_fs_delete(state, "/eMMC/applog/other.log")["path"] == "/eMMC/applog/other.log"


def test_fs_delete_refuses_a_blank_path_instead_of_defaulting_to_the_root() -> None:
    # mkp_fs_list answers a blank path with the root; here that default is a wipe.
    state = make_state()
    with pytest.raises(RuntimeError, match="path is required"):
        impl_fs_delete(state, "   ")
    assert state.ctrl.delete_calls == []


def test_fs_clean_expands_relative_paths_and_keeps_an_explicit_root() -> None:
    state = make_state()
    body = impl_fs_clean(state, "sub")
    assert body["directive"] == "clean_dir"
    assert body["status"] == "cleaned"
    assert body["path"] == "/eMMC/applog/sub"
    assert state.ctrl.clean_calls == [("/eMMC/applog/sub", _sync_timeout(state))]
    # clean_dir does not compose in the SDK, so the list_dir rule is applied here.
    # An explicit absolute root is still honoured: documented, but still a wipe.
    assert impl_fs_clean(state, "/eMMC/applog")["path"] == "/eMMC/applog"
    with pytest.raises(RuntimeError, match="path is required"):
        impl_fs_clean(state, "")
    assert len(state.ctrl.clean_calls) == 2


def test_destructive_file_failures_surface_verbatim() -> None:
    state = make_state()
    state.ctrl.delete_error = DirectiveTimeoutError("timeout waiting for sync output: delete_file")
    with pytest.raises(DirectiveTimeoutError):
        impl_fs_delete(state, "gone")
    state.ctrl.delete_error = None
    state.ctrl.clean_error = RuntimeError("only can clean directory in working directory")
    with pytest.raises(RuntimeError, match="only can clean directory"):
        impl_fs_clean(state, "/tmp/outside")


# ---------------------------------------------------------------------------
# P2: mouse injection
# ---------------------------------------------------------------------------
def test_mouse_move_sends_relative_deltas_only() -> None:
    state = make_state()
    body = impl_mouse(state, "move", x=-400, y=-400)
    assert body == {
        "ok": True,
        "directive": "m10",
        "action": "move",
        "x": -400,
        "y": -400,
        "status": "sent",
    }
    option = state.sfport.mouse_calls[0]
    assert option.to_cli_fragment() == "--x -400 --y -400"
    # sync_ignore_output is what turns the device ack into the only error signal.
    assert option.sync_ignore_output is True


def test_mouse_wheel_and_button_send_only_their_own_knob() -> None:
    state = make_state()
    wheel = impl_mouse(state, "wheel", wheel=-3, x=99, y=99)
    assert wheel["wheel"] == -3
    assert "x" not in wheel and "y" not in wheel
    assert state.sfport.mouse_calls[-1].to_cli_fragment() == "--w -3"
    button = impl_mouse(state, "button", button=3)
    assert button["button"] == 3
    assert state.sfport.mouse_calls[-1].to_cli_fragment() == "--b 3"


def test_mouse_release_drops_every_button() -> None:
    state = make_state()
    body = impl_mouse(state, "release")
    assert body["action"] == "release"
    assert "button" not in body
    assert state.sfport.mouse_calls[-1].to_cli_fragment() == "--b 0"


def test_mouse_rejects_noop_and_unknown_arguments() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="non-zero x or y"):
        impl_mouse(state, "move")
    with pytest.raises(RuntimeError, match="non-zero wheel"):
        impl_mouse(state, "wheel", wheel=0)
    with pytest.raises(RuntimeError, match="button mask 5"):
        impl_mouse(state, "button", button=5)
    with pytest.raises(RuntimeError, match="unknown m10 action"):
        impl_mouse(state, "drag")
    assert state.sfport.mouse_calls == []


# ---------------------------------------------------------------------------
# P2: keyboard injection
# ---------------------------------------------------------------------------
def test_key_tap_uses_the_example_combination_pattern() -> None:
    state = make_state()
    body = impl_key(state, "tap", keys="mod_lctrl s")
    # keys echoes the normalised names the wire actually carries.
    assert body["keys"] == "MOD_LCTRL S"
    assert body["status"] == "sent"
    # A tap holds nothing, so there is nothing to report.
    assert "held_keys" not in body
    option = state.sfport.keypad_calls[0]
    assert option.mod_keys == ["MOD_LCTRL"]
    assert "S" in option.keys
    assert option.release == 1
    assert _pressed_caches() == ([], [])


def test_key_down_then_up_pairs_through_the_pressed_cache() -> None:
    state = make_state()
    down = impl_key(state, "down", key="MOD_LSHIFT")
    assert down["held_keys"] == ["MOD_LSHIFT"]
    up = impl_key(state, "up", key="MOD_LSHIFT")
    assert up["held_keys"] == []
    # key_up sends a release tap plus the remaining-hold frame.
    assert len(state.sfport.keypad_calls) >= 2
    assert _pressed_caches() == ([], [])


def test_key_release_all_drops_every_held_key() -> None:
    state = make_state()
    impl_key(state, "down", key="A")
    assert _pressed_caches()[1] == ["A"]
    body = impl_key(state, "release_all")
    assert body["action"] == "release_all"
    assert body["held_keys"] == []
    assert "keys" not in body
    assert _pressed_caches() == ([], [])
    assert state.sfport.keypad_calls[-1].release == 0


def test_key_rejects_unknown_names_and_bad_combinations() -> None:
    state = make_state()
    with pytest.raises(KeyError, match="unknown key name"):
        impl_key(state, "tap", keys="NOPE")
    assert state.sfport.keypad_calls == []
    assert _pressed_caches() == ([], [])
    with pytest.raises(RuntimeError, match="needs key or keys"):
        impl_key(state, "tap")
    with pytest.raises(RuntimeError, match="needs exactly one key"):
        impl_key(state, "down", keys="A B")
    with pytest.raises(RuntimeError, match="up needs exactly one key; got 0"):
        impl_key(state, "up")
    with pytest.raises(RuntimeError, match="unknown kpad action"):
        impl_key(state, "type", key="A")


def test_unknown_key_hint_names_the_key_table() -> None:
    body = _error_envelope("mkp_key", KeyError("unknown key name: NOPE"))
    assert "key table" in body["hint"]


# ---------------------------------------------------------------------------
# P2 over the wire: replay lifecycle, progress notifications, writers
# ---------------------------------------------------------------------------
def test_replay_round_trip_through_the_protocol() -> None:
    """aplay, its conflict envelope, the wait, then cleanup and injection."""
    from mcp.shared.memory import create_connected_server_and_client_session

    state = _fast_replay_state()
    insert_record(state, "wire-replay")
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            started = await session.call_tool("mkp_replay_start", {"record_id": "wire-replay"})
            conflict = await session.call_tool("mkp_replay_start", {"record_id": "wire-replay"})
            waited = await session.call_tool("mkp_replay_wait", {"timeout_ms": 3000, "poll_ms": 100})
            deleted = await session.call_tool("mkp_fs_delete", {"path": "wire-take"})
            cleaned = await session.call_tool("mkp_fs_clean", {"path": "wire-dir"})
            mouse = await session.call_tool("mkp_mouse", {"action": "move", "x": -10, "y": -20})
            key = await session.call_tool("mkp_key", {"action": "tap", "keys": "MOD_LCTRL S"})
            return started, conflict, waited, deleted, cleaned, mouse, key

    started, conflict, waited, deleted, cleaned, mouse, key = asyncio.run(go())
    try:
        start_body = started.structuredContent
        assert started.isError is False
        assert start_body["status"] == "started"
        assert start_body["id"] == "wire-replay"

        conflict_body = conflict.structuredContent
        assert conflict.isError is False
        assert conflict_body["ok"] is False
        assert conflict_body["error_type"] == "StateConflictError"
        assert conflict_body["directive"] == "mkp_replay_start"
        assert conflict_body["retry_after_seconds"] >= 1
        assert conflict_body["estimated_done_at"].endswith("Z")
        assert conflict_body["release_after"].endswith("Z")

        waited_body = waited.structuredContent
        assert waited_body["ok"] is True
        assert waited_body["completed"] is True
        assert waited_body["timed_out"] is False
        assert waited_body["timeout_ms"] == 3000
        assert waited_body["poll_ms"] == 100

        assert deleted.structuredContent["path"] == "/eMMC/applog/wire-take.log"
        assert cleaned.structuredContent["path"] == "/eMMC/applog/wire-dir"
        assert mouse.structuredContent == {
            "ok": True,
            "directive": "m10",
            "action": "move",
            "x": -10,
            "y": -20,
            "status": "sent",
        }
        assert key.structuredContent["keys"] == "MOD_LCTRL S"
        assert state.ctrl.delete_calls
        assert state.ctrl.clean_calls
        assert len(state.sfport.mouse_calls) == 1
        assert len(state.sfport.keypad_calls) == 1
    finally:
        _reset_replay_window(state)


def test_replay_wait_reports_progress_notifications() -> None:
    """The client-facing reason mkp_replay_wait exists at all."""
    from mcp.shared.memory import create_connected_server_and_client_session

    state = _fast_replay_state()
    insert_record(state, "notified")
    impl_replay_start(state, "notified")
    app = create_mcp_server(settings=state.settings, state=state)
    seen: list[tuple[float, float | None, str | None]] = []

    # mcp 1.30 invokes the callback as ``await cb(progress, total, message)``.
    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        seen.append((progress, total, message))

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            return await session.call_tool(
                "mkp_replay_wait",
                {"timeout_ms": 5000, "poll_ms": 50},
                progress_callback=on_progress,
            )

    try:
        result = asyncio.run(go())
    finally:
        _reset_replay_window(state)
    assert result.structuredContent["completed"] is True
    # A ~100ms window polled every 50ms must have produced at least one
    # notification; the first one is sent before the first sleep.
    assert seen, "progress notifications are the whole point of mkp_replay_wait"
    assert seen[0][1] == 5000.0
    assert "replay" in (seen[0][2] or "")
    assert [entry[0] for entry in seen] == sorted(entry[0] for entry in seen)


def test_replay_wait_without_a_progress_token_still_answers() -> None:
    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state()
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            return await session.call_tool("mkp_replay_wait", {"timeout_ms": 0})

    result = asyncio.run(go())
    body = result.structuredContent
    assert body["completed"] is True
    assert body["timeout_ms"] == 0


def test_p2_writers_stay_in_the_envelope_when_the_device_is_missing() -> None:
    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state(detach_port=True)
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            deleted = await session.call_tool("mkp_fs_delete", {"path": "x"})
            mouse = await session.call_tool("mkp_mouse", {"action": "release"})
            key = await session.call_tool("mkp_key", {"action": "release_all"})
            replay = await session.call_tool("mkp_replay_start", {"record_id": "x"})
            return deleted, mouse, key, replay

    deleted, mouse, key, replay = asyncio.run(go())
    for result in (deleted, mouse, key, replay):
        assert result.isError is False
        assert result.structuredContent["ok"] is False
        assert result.structuredContent["error_type"] == "RuntimeError"


# ---------------------------------------------------------------------------
# P3: record-store delete (record_delete)
# ---------------------------------------------------------------------------
def test_record_delete_drops_the_row_and_the_device_file() -> None:
    state = make_state()
    insert_record(state, "rec-1")
    body = impl_record_delete(state, "rec-1")
    assert body == {
        "ok": True,
        "directive": "record_delete",
        "id": "rec-1",
        "file_deleted": True,
    }
    assert state.ctrl.delete_calls == [("/eMMC/applog/rec-1.log", _sync_timeout(state))]
    assert impl_macro_list(state)["records"] == []
    # A second call is a plain "record not found", not another success.
    with pytest.raises(RuntimeError, match="record not found"):
        impl_record_delete(state, "rec-1")


def test_record_delete_of_a_row_without_a_device_path_skips_the_device() -> None:
    # The endpoint only calls delete_file when the row names a path, so a bare
    # bookkeeping row is removable with no file_deleted key in the answer.
    state = make_state()
    insert_record(state, "row-only", mkp_path="")
    body = impl_record_delete(state, "row-only")
    assert body == {"ok": True, "directive": "record_delete", "id": "row-only"}
    assert "file_deleted" not in body
    assert state.ctrl.delete_calls == []
    assert impl_macro_list(state)["records"] == []


def test_record_delete_keeps_the_row_when_the_device_file_fails() -> None:
    # Ordering is the contract: file first, row second. A device failure has to
    # leave the recording listed rather than orphaning a file on the device.
    state = make_state()
    insert_record(state, "rec-2")
    state.ctrl.delete_error = DirectiveTimeoutError("timeout waiting for sync output: delete_file")
    with pytest.raises(DirectiveTimeoutError):
        impl_record_delete(state, "rec-2")
    assert [row["unique_id"] for row in impl_macro_list(state)["records"]] == ["rec-2"]


def test_record_delete_guards_the_database_the_id_and_the_lookup() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="missing record id"):
        impl_record_delete(state, "   ")
    with pytest.raises(RuntimeError, match="record not found"):
        impl_record_delete(state, "never-recorded")
    assert state.ctrl.delete_calls == []
    detached = make_state(detach_db=True)
    with pytest.raises(RuntimeError, match="database is not initialized"):
        impl_record_delete(detached, "rec-1")


def test_record_delete_can_clean_a_row_with_no_serial_handle_at_all() -> None:
    # No _require_serial on purpose: the endpoint deletes a pathless row without
    # touching the serial handle, so a degraded server can still tidy its store.
    state = make_state(detach_port=True)
    insert_record(state, "stale", mkp_path="")
    body = impl_record_delete(state, "stale")
    assert body["ok"] is True
    assert "file_deleted" not in body
    assert impl_macro_list(state)["records"] == []


def test_record_delete_refuses_only_the_record_being_replayed() -> None:
    state = make_state()
    insert_record(state, "playing")
    insert_record(state, "waiting")
    now = datetime.now(UTC)
    with state.replay_lock:
        state.replay_running = True
        state.current_replay_id = "playing"
        state.replay_started_at = now
        state.replay_done_at = now
        state.replay_release_at = now + timedelta(seconds=60)
    with pytest.raises(StateConflictError, match="record is currently being replayed") as raised:
        impl_record_delete(state, "playing")
    assert 59 <= raised.value.payload["retry_after_seconds"] <= 61
    assert state.ctrl.delete_calls == []
    assert [row["unique_id"] for row in impl_macro_list(state)["records"]] == ["playing", "waiting"]
    # A replay window over a different record never blocks this delete.
    assert impl_record_delete(state, "waiting")["ok"] is True
    _reset_replay_window(state)


# ---------------------------------------------------------------------------
# P4: file transfer, log conversion, Wi-Fi and link info
# ---------------------------------------------------------------------------

JOIN_SECRET = "hunter2023"


def credential_failure(secret: str) -> Exception:
    """A timeout that carries the credential in every diagnostic field it owns.

    This is the shape the real SDK produces on a slow association: the message
    embeds the directive line that was sent, the notes embed a preview of the serial
    buffer, and a payload can repeat the message. Any one of the three would leak the
    password through the failure envelope, the server log, or both.
    """
    error = DirectiveTimeoutError(f"join timeout after 30.0s: join mkp-lab {secret}")
    error.__notes__ = [
        f"serial summary: -> join mkp-lab {secret}",
        "serial debug saved to .mkp-debug/20261208T120000Z_run_join.log",
    ]
    error.payload = {"directive": f"join mkp-lab {secret}", "timeout_seconds": 30.0}
    return error


def test_file_get_addresses_the_file_server_and_keeps_bytes_off_the_wire() -> None:
    state = make_state()
    body = impl_file_get(state, "demos/demo.zip")
    assert body == {
        "ok": True,
        "directive": "aget",
        "path": "demos/demo.zip",
        "status": "GET status=200",
    }
    option, timeout = state.ctrl.get_calls[0]
    # Verbatim: aget addresses the file server, so there is no /eMMC/applog expansion.
    assert option.filepath == "demos/demo.zip"
    assert timeout == 30.0, "a transfer gets the 30s example budget, not the 12s sync default"


def test_file_put_uploads_a_device_path() -> None:
    state = make_state()
    body = impl_file_put(state, "/eMMC/applog/demo.log")
    assert body["directive"] == "aput"
    assert body["status"] == "Upload OK"
    option, timeout = state.ctrl.put_calls[0]
    assert option == APutOption(filepath="/eMMC/applog/demo.log")
    assert timeout == 30.0


def test_transfer_tools_refuse_a_blank_path_before_touching_the_device() -> None:
    state = make_state()
    for tool, call in (
        ("mkp_file_get", lambda: impl_file_get(state, "  ")),
        ("mkp_file_put", lambda: impl_file_put(state, "")),
        ("mkp_log_info", lambda: impl_log_info(state, " ")),
    ):
        with pytest.raises(RuntimeError, match=f"{tool} requires"):
            call()
    assert state.ctrl.get_calls == state.ctrl.put_calls == state.ctrl.inspect_calls == []


def test_transfer_tools_reject_whitespace_before_the_wire() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="must not contain whitespace") as raised:
        impl_file_get(state, "demos/my file.zip")
    assert "space-separated" in str(raised.value)
    assert state.ctrl.get_calls == []


def test_log_dump_writes_the_json_host_side_and_keeps_events_out_of_the_answer(tmp_path) -> None:
    state = make_state()
    destination = tmp_path / "nested" / "demo.json"
    body = impl_log_dump(state, "/eMMC/applog/demo.log", str(destination))
    assert body["directive"] == "adumj"
    assert body["path"] == "/eMMC/applog/demo.log"
    assert body["output_path"] == str(destination)
    assert body["event_count"] == 2
    assert body["format"] == "mkp-actions"
    assert body["version"] == "1"
    assert body["meta"] == {"width": 1920, "height": 1080, "startX": 0, "startY": 0}
    # The events are the whole reason this tool writes a file: a long recording is
    # megabytes, and inlining it is what would cost the agent its context window.
    assert "events" not in body
    written = json.loads(destination.read_text(encoding="utf-8"))
    assert written["format"] == "mkp-actions"
    assert len(written["events"]) == 2
    assert body["bytes"] == len(destination.read_bytes())
    assert destination.parent.is_dir(), "parents are created rather than refused"


def test_log_dump_refuses_to_replace_an_existing_host_file(tmp_path) -> None:
    state = make_state()
    destination = tmp_path / "demo.json"
    destination.write_text("keep me", encoding="utf-8")
    with pytest.raises(RuntimeError, match="would replace the existing host file") as raised:
        impl_log_dump(state, "/eMMC/applog/demo.log", str(destination))
    assert "overwrite=true" in str(raised.value)
    # The refusal happens before the device is asked, so a refused call is free.
    assert state.ctrl.dump_calls == []
    assert destination.read_text(encoding="utf-8") == "keep me"

    body = impl_log_dump(state, "/eMMC/applog/demo.log", str(destination), overwrite=True)
    assert body["ok"] is True
    assert len(state.ctrl.dump_calls) == 1


def test_log_dump_needs_both_a_device_path_and_a_host_path() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="mkp_log_dump requires log_path"):
        impl_log_dump(state, " ", "/tmp/demo.json")
    with pytest.raises(RuntimeError, match="mkp_log_dump requires output_path"):
        impl_log_dump(state, "/eMMC/applog/demo.log", "  ")
    assert state.ctrl.dump_calls == []


def test_json_to_log_sends_both_device_paths() -> None:
    state = make_state()
    body = impl_json_to_log(state, "/eMMC/applog/demo.json", "/eMMC/applog/demo.log")
    assert body == {
        "ok": True,
        "directive": "ajson2log",
        "json_path": "/eMMC/applog/demo.json",
        "output_log_path": "/eMMC/applog/demo.log",
        "status": "converted",
    }
    option, timeout = state.ctrl.json2log_calls[0]
    assert option == AJSON2LogOption(jsonpath="/eMMC/applog/demo.json", outputlogpath="/eMMC/applog/demo.log")
    assert timeout == 30.0


def test_json_to_log_requires_both_paths() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="mkp_json_to_log requires output_log_path"):
        impl_json_to_log(state, "/eMMC/applog/demo.json", "")
    assert state.ctrl.json2log_calls == []


def test_wifi_join_queries_the_saved_state_when_nothing_is_sent() -> None:
    state = make_state()
    body = impl_wifi_join(state)
    assert body == {
        "ok": True,
        "directive": "join",
        "mode": "query",
        "status": "connected",
    }
    option, timeout = state.ctrl.join_calls[0]
    assert option is None
    assert timeout == 30.0
    # A query carries no credential, so the port is never touched.
    assert state.sfport.registered_secrets == []


def test_wifi_join_sends_a_credential_it_never_echoes() -> None:
    state = make_state()
    body = impl_wifi_join(state, "mkp-lab", JOIN_SECRET)
    assert body == {
        "ok": True,
        "directive": "join",
        "mode": "join",
        "ssid": "mkp-lab",
        "status": "connected",
    }
    assert JOIN_SECRET not in json.dumps(body)
    option, _timeout = state.ctrl.join_calls[0]
    assert option == JoinOption(ssid="mkp-lab", password=JOIN_SECRET)
    # Registered for the exchange, released after it: the window a reader has is
    # as short as the directive itself.
    assert state.sfport.registered_secrets == [JOIN_SECRET]
    assert state.sfport.unregistered_secrets == [JOIN_SECRET]
    assert state.sfport.redact(JOIN_SECRET) == JOIN_SECRET, "nothing stays registered"


def test_wifi_join_refuses_a_half_credential_without_repeating_it() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="needs ssid and password together") as raised:
        impl_wifi_join(state, "", JOIN_SECRET)
    assert JOIN_SECRET not in str(raised.value)
    with pytest.raises(RuntimeError, match="needs ssid and password together"):
        impl_wifi_join(state, "mkp-lab", "")
    assert state.ctrl.join_calls == []


def test_wifi_join_rejects_whitespace_in_either_half_of_the_credential() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="mkp_wifi_join ssid must not contain whitespace"):
        impl_wifi_join(state, "mkp lab", JOIN_SECRET)
    with pytest.raises(RuntimeError, match="mkp_wifi_join password must not contain whitespace") as raised:
        impl_wifi_join(state, "mkp-lab", "hunter 2023")
    assert "hunter 2023" not in str(raised.value)
    assert state.ctrl.join_calls == []


def test_wifi_join_failure_is_scrubbed_before_the_envelope() -> None:
    state = make_state()
    state.ctrl.join_error = credential_failure(JOIN_SECRET)
    with pytest.raises(DirectiveTimeoutError) as raised:
        impl_wifi_join(state, "mkp-lab", JOIN_SECRET)
    error = raised.value
    assert JOIN_SECRET not in str(error)
    assert JOIN_SECRET not in " ".join(getattr(error, "__notes__", []))
    assert JOIN_SECRET not in json.dumps(error.payload)
    # Cloning keeps the machine-readable half of the envelope: the caller still
    # learns it was a timeout, which is what the retry hint depends on.
    assert isinstance(error, DirectiveTimeoutError)
    body = _error_envelope("mkp_wifi_join", error)
    assert JOIN_SECRET not in json.dumps(body)
    assert body["error_type"] == "DirectiveTimeoutError"
    assert REDACTED_SECRET in body["error"]
    assert "mkp_status" in body["hint"]
    # The unredacted original must not survive next to the scrubbed copy.
    assert error.__context__ is None


def test_wifi_join_releases_the_secret_even_when_the_device_fails() -> None:
    state = make_state()
    state.ctrl.join_error = credential_failure(JOIN_SECRET)
    with pytest.raises(DirectiveTimeoutError):
        impl_wifi_join(state, "mkp-lab", JOIN_SECRET)
    assert state.sfport.registered_secrets == [JOIN_SECRET]
    assert state.sfport.unregistered_secrets == [JOIN_SECRET]
    assert state.sfport.redact(JOIN_SECRET) == JOIN_SECRET


def test_wifi_join_password_stays_out_of_the_answer_and_the_log(caplog) -> None:
    """End to end: the failure path an agent actually sees.

    ``_failure`` both logs and returns the envelope, and the same message text goes
    to ``ctx.warning``, so one unscrubbed field would reach two sinks at once.
    """
    import logging

    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state()
    state.ctrl.join_error = credential_failure(JOIN_SECRET)
    app = create_mcp_server(settings=state.settings, state=state)

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            return (
                await session.call_tool(
                    "mkp_wifi_join",
                    {"ssid": "mkp-lab", "password": JOIN_SECRET},
                )
            ).structuredContent

    with caplog.at_level(logging.WARNING, logger="mkp_python.mcp_server.server"):
        body = asyncio.run(go())

    assert body["ok"] is False
    assert body["error_type"] == "DirectiveTimeoutError"
    assert JOIN_SECRET not in json.dumps(body)
    assert JOIN_SECRET not in caplog.text


def test_wifi_auto_queries_with_no_argument_and_sets_with_one() -> None:
    state = make_state()
    queried = impl_wifi_auto(state)
    assert queried == {
        "ok": True,
        "directive": "wifi_auto",
        "mode": "query",
        "state": "on",
    }
    assert state.ctrl.wifi_auto_calls[0][0] is None
    enabled = impl_wifi_auto(state, "1")
    assert enabled["mode"] == "set"
    assert state.ctrl.wifi_auto_calls[1][0] == WifiAutoOption(state="1")


def test_wifi_auto_rejects_anything_outside_the_accepted_set() -> None:
    state = make_state()
    with pytest.raises(RuntimeError, match="unknown wifi_auto state") as raised:
        impl_wifi_auto(state, "2")
    assert "1 to enable" in str(raised.value)
    assert state.ctrl.wifi_auto_calls == []


def test_http_base_query_and_set_report_the_value_the_device_holds() -> None:
    state = make_state()
    queried = impl_http_base(state)
    assert queried == {
        "ok": True,
        "directive": "ahttpbase",
        "mode": "query",
        "ahttpbase": "http://127.0.0.1:8033",
    }
    changed = impl_http_base(state, "http://192.168.1.20:8033")
    assert changed["mode"] == "set"
    assert changed["ahttpbase"] == "http://192.168.1.20:8033"
    assert state.ctrl.http_base_calls[1][0] == AHTTPBaseOption(url="http://192.168.1.20:8033")
    with pytest.raises(RuntimeError, match="mkp_http_base url must not contain whitespace"):
        impl_http_base(state, "http://a b")


def test_alive_keeps_the_wire_spelling_of_the_heartbeat_key() -> None:
    state = make_state()
    body = impl_alive(state)
    assert body == {"ok": True, "directive": "alive", "heartbeat": {"timetamp": 123456}}
    assert state.ctrl.alive_calls == [12.0]


def test_log_info_returns_the_parsed_header() -> None:
    state = make_state()
    body = impl_log_info(state, "/eMMC/applog/demo.log")
    assert body["directive"] == "ainsp"
    assert body["path"] == "/eMMC/applog/demo.log"
    assert body["log"] == {
        "seconds": 1,
        "milsec": 250,
        "width": 1920,
        "heigh": 1080,
        "stpos": {"x": 1, "y": 2},
    }
    assert state.ctrl.inspect_calls == [("/eMMC/applog/demo.log", 12.0)]


def test_p4_tools_report_a_closed_port_rather_than_a_false_success() -> None:
    state = make_state(detach_port=True)
    for call in (
        lambda: impl_file_get(state, "demo.zip"),
        lambda: impl_file_put(state, "/eMMC/applog/demo.log"),
        lambda: impl_alive(state),
        lambda: impl_wifi_join(state),
        lambda: impl_log_info(state, "/eMMC/applog/demo.log"),
    ):
        with pytest.raises(RuntimeError, match="serial port is not initialized"):
            call()


def test_p4_tools_round_trip_over_the_protocol(tmp_path) -> None:
    """The wrapper layer is new glue: prove the arguments arrive unscrambled.

    ``mkp_wifi_auto`` is the interesting one - its tool argument is ``state`` while
    its handler parameter is ``auto_state``, because the wrapper also forwards an
    ``APIState`` called ``state``. A mix-up there is invisible to the pure handler
    tests above.
    """
    from mcp.shared.memory import create_connected_server_and_client_session

    state = make_state()
    app = create_mcp_server(settings=state.settings, state=state)
    destination = tmp_path / "dump.json"

    async def go():
        async with create_connected_server_and_client_session(app) as session:
            got = await session.call_tool("mkp_file_get", {"path": "demos/demo.zip"})
            put = await session.call_tool("mkp_file_put", {"path": "/eMMC/applog/demo.log"})
            dumped = await session.call_tool(
                "mkp_log_dump",
                {"log_path": "/eMMC/applog/demo.log", "output_path": str(destination)},
            )
            converted = await session.call_tool(
                "mkp_json_to_log",
                {"json_path": "/eMMC/applog/demo.json", "output_log_path": "/eMMC/applog/demo.log"},
            )
            auto = await session.call_tool("mkp_wifi_auto", {"state": "1"})
            base = await session.call_tool("mkp_http_base", {"url": "http://192.168.1.20:8033"})
            alive = await session.call_tool("mkp_alive", {})
            info = await session.call_tool("mkp_log_info", {"path": "/eMMC/applog/demo.log"})
            return {
                "got": got.structuredContent,
                "put": put.structuredContent,
                "dumped": dumped.structuredContent,
                "converted": converted.structuredContent,
                "auto": auto.structuredContent,
                "base": base.structuredContent,
                "alive": alive.structuredContent,
                "info": info.structuredContent,
            }

    outcome = asyncio.run(go())
    assert outcome["got"]["status"] == "GET status=200"
    assert outcome["put"]["status"] == "Upload OK"
    assert outcome["dumped"]["event_count"] == 2
    assert destination.is_file()
    assert outcome["converted"]["status"] == "converted"
    assert outcome["auto"] == {
        "ok": True,
        "directive": "wifi_auto",
        "mode": "set",
        "state": "on",
    }
    assert state.ctrl.wifi_auto_calls[0][0] == WifiAutoOption(state="1")
    assert outcome["base"]["ahttpbase"] == "http://192.168.1.20:8033"
    assert outcome["alive"]["heartbeat"]["timetamp"] == 123456
    assert outcome["info"]["log"]["width"] == 1920

# ---------------------------------------------------------------------------
# Startup and transport: a missing device means a degraded server, not a dead one
# ---------------------------------------------------------------------------


def test_startup_degrades_when_the_serial_port_cannot_be_opened() -> None:
    """``APIState`` opens the port eagerly, so the lifespan needs a fallback.

    Without it the server raises during startup and the agent is left with a process
    that never finishes the handshake. Here the in-memory session stands in for the
    transport; the subprocess test below covers the real stdio pipe.
    """
    from mcp.shared.memory import create_connected_server_and_client_session

    async def go() -> dict[str, Any]:
        app = create_mcp_server(settings=make_settings(sf_port="MKP-NO-SUCH-PORT"))
        async with create_connected_server_and_client_session(app) as session:
            tools = (await session.list_tools()).tools
            status = (await session.call_tool("mkp_status", {})).structuredContent
            ports = (await session.call_tool("mkp_list_ports", {})).structuredContent
            replay = (await session.call_tool("mkp_replay_status", {})).structuredContent
            deleted = (await session.call_tool("mkp_fs_delete", {"path": "  "})).structuredContent
        return {"tools": tools, "status": status, "ports": ports, "replay": replay, "deleted": deleted}

    outcome = asyncio.run(go())
    assert sorted(tool.name for tool in outcome["tools"]) == sorted(spec.name for spec in TOOL_SPECS)
    status = outcome["status"]
    assert status["ok"] is True
    assert status["status"] == "degraded"
    assert status["ready"] is False
    assert status["serial"]["port_open"] is False
    assert outcome["ports"]["ok"] is True, "port enumeration is the agent recovery path and needs no open port"
    assert outcome["replay"]["ok"] is True
    assert outcome["deleted"]["ok"] is False
    assert "/eMMC/applog" in outcome["deleted"]["error"]


def test_stdio_transport_serves_the_contract_from_a_subprocess(tmp_path) -> None:
    """The transport an agent actually registers: real subprocess, real stdio, no device.

    Every other contract test drives the server in this process, so this one is the
    only evidence for the handshake, the tool/resource discovery, and the startup
    degrade path over an actual pipe. The timeout is generous because the child pays
    a full interpreter start-up.
    """
    import os
    import sys

    import mkp_python
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from mkp_python.mcp_server.spec import SERVER_NAME

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mkp_python.mcp_server.server", "--log-level", "ERROR"],
        env={
            **os.environ,
            "PYTHONPATH": str(Path(mkp_python.__file__).resolve().parents[1]),
            "MKP_SF_PORT": "MKP-NO-SUCH-PORT",
            "MKP_DATABASE_URL": "sqlite+pysqlite:///" + (tmp_path / "macro.sqlite3").as_posix(),
        },
    )

    async def go() -> dict[str, Any]:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                tools = (await session.list_tools()).tools
                resources = (await session.list_resources()).resources
                status = (await session.call_tool("mkp_status", {})).structuredContent
                deleted = (await session.call_tool("mkp_fs_delete", {"path": " "})).structuredContent
                return {
                    "name": initialized.serverInfo.name,
                    "tools": sorted(tool.name for tool in tools),
                    "resources": sorted(str(resource.uri) for resource in resources),
                    "status": status,
                    "deleted": deleted,
                }

    outcome = asyncio.run(asyncio.wait_for(go(), 120))
    assert outcome["name"] == SERVER_NAME
    assert outcome["tools"] == sorted(spec.name for spec in TOOL_SPECS)
    assert outcome["resources"] == sorted(spec.uri for spec in RESOURCE_SPECS)
    assert outcome["status"]["ok"] is True
    assert outcome["status"]["status"] == "degraded"
    assert outcome["deleted"]["ok"] is False
