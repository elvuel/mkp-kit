"""Tool implementations for the MKP MCP server.

Pure functions of ``(state, arguments) -> envelope``. They import nothing from
``mcp`` so the whole surface stays testable without an MCP client, and so a
future port can reimplement them against the same contract in
``docs/mcp-server-spec.md``.

The P1 recording handlers reproduce ``POST /api/v1/directives/alog``,
``/astop`` and ``/acancel`` from ``mkp_python.server`` against the same
``APIState``, including the ``alog_lock`` handoff that decides whether a take
is persisted. The P2 handlers mirror ``aplay`` and add the four directives that
have no HTTP twin (``delete_file``, ``clean_dir``, ``m10``, ``kpad``).
``replay_wait`` is the one entry with no directive of its own: the device has no
replay-progress query, so the wait loop lives in ``server.py`` where it can emit
MCP progress notifications, and ``impl_replay_wait`` only formats the answer.

P3 adds ``impl_record_delete``, the record-store twin of the P2 device-file cleanup,
mirroring ``DELETE /api/v1/directives/records/{record_id}``. P4 closes the last nine
directives: the file transfer pair ``aget`` / ``aput``, the conversion pair
``adumj`` / ``ajson2log``, the network group ``join`` / ``wifi_auto`` / ``ahttpbase``,
and the two info reads ``alive`` / ``ainsp``. None of them has an HTTP endpoint, so
the SDK helper and its example are the baseline, and two of them trade in files:
``adumj`` writes its JSON to a host path instead of inlining events, and a Wi-Fi
password is scrubbed from everything this module can touch.

Every return value is JSON-serializable and keeps the ``{"ok": bool, ...}``
envelope used by the FastAPI surface in ``mkp_python.server``.
"""

from __future__ import annotations

import json
import os
import platform
import threading
import uuid
from dataclasses import asdict, is_dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..models import (
    AGetOption,
    AHTTPBaseOption,
    AJSON2LogOption,
    APutOption,
    FileNode,
    JoinOption,
    KpadOption,
    LogLength,
    LogOption,
    M10Option,
    WifiAutoOption,
    normalize_kpad_key,
)
from ..sdk import (
    MKP_USB_PID,
    MKP_USB_VID,
    REDACTED_SECRET,
    compose_log_directory,
    compose_log_fullpath,
    key_down,
    key_up,
    keypad_release_all,
    mouse_release_all,
)
from ..server import APP_VERSION, AlogSession, MacroRecord, SERIAL_SYNC_TIMEOUT_GRACE_MS

if TYPE_CHECKING:  # pragma: no cover
    from ..server import APIState

ROOT_DIR = "/eMMC/applog"
DEFAULT_MAX_NODES = 400
MAX_LIMITS = 10


class StateConflictError(RuntimeError):
    """The server already holds a resource this tool needs.

    The class name reaches the agent as ``error_type``, which is how the HTTP
    surface answers ``409`` in a protocol without status codes. Keyword extras
    carry the retry hints an HTTP ``409`` body would carry (``retry_after_seconds``
    and the replay timestamps); ``server._error_envelope`` merges them into the
    failure envelope because MCP has no status codes to put them in.
    """

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.payload: dict[str, Any] = {key: value for key, value in extra.items() if value is not None}


def jsonable(value: Any) -> Any:
    """Convert dataclasses and datetimes into JSON-serializable structures.

    Aware UTC datetimes render with a ``Z`` suffix so an agent sees one timestamp
    format whichever door it entered. That matches the HTTP surface because its
    endpoints are annotated ``dict[str, object]`` and pydantic does that encoding
    - note that ``fastapi.encoders.jsonable_encoder`` does *not*: it keeps
    ``+00:00``, so it is the wrong reference to diff this against.
    """
    if isinstance(value, (datetime, date, time)):
        text = value.isoformat()
        if isinstance(value, datetime) and text.endswith("+00:00"):
            text = text[:-6] + "Z"
        return text
    if is_dataclass(value) and not isinstance(value, type):
        return {key: jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


def sync_timeout(state: "APIState") -> float:
    """Same grace policy the HTTP server applies to synchronous directives."""
    return (state.settings.sync_directive_timeout_ms + SERIAL_SYNC_TIMEOUT_GRACE_MS) / 1000.0


def _require_serial(state: "APIState") -> None:
    if state.sfport is None:
        raise RuntimeError("serial port is not initialized")


def impl_status(state: "APIState") -> dict[str, Any]:
    """Mirror of ``GET /health`` plus the shared ``directive`` key."""
    serial_snapshot = None
    serial_ready = False
    if state.sfport is not None:
        snapshot = state.sfport.snapshot_status()
        serial_snapshot = jsonable(asdict(snapshot))
        serial_ready = snapshot.port_open and snapshot.read_loop_running and not snapshot.read_closed
    db_ready = state.engine is not None
    ready = serial_ready and db_ready
    return {
        "ok": True,
        "directive": "status",
        "status": "up" if ready else "degraded",
        "ready": ready,
        "db_ready": db_ready,
        "serial": serial_snapshot,
        "alog": jsonable(state.snapshot_alog_state()),
        "replay": jsonable(state.snapshot_replay_state()),
    }


def impl_version(state: "APIState") -> dict[str, Any]:
    """Mirror of ``GET /api/v1/version``."""
    _require_serial(state)
    mkp_version = state.ctrl.aversion(timeout=sync_timeout(state))
    payload = jsonable(asdict(mkp_version)) if is_dataclass(mkp_version) else jsonable(mkp_version)
    return {"ok": True, "directive": "version", "mkp_server": APP_VERSION, "mkp_device": payload}


def impl_sn(state: "APIState") -> dict[str, Any]:
    _require_serial(state)
    sn = state.ctrl.device_sn(timeout=sync_timeout(state))
    return {"ok": True, "directive": "sn", "sn": getattr(sn, "sn", str(sn))}


def impl_list_ports() -> dict[str, Any]:
    from serial.tools import list_ports

    ports: list[dict[str, Any]] = []
    for port in list_ports.comports():
        vid = f"{port.vid:04X}" if port.vid is not None else ""
        pid = f"{port.pid:04X}" if port.pid is not None else ""
        ports.append(
            {
                "device": port.device,
                "description": port.description or "",
                "vid": vid,
                "pid": pid,
                "is_mkp": vid == MKP_USB_VID and pid == MKP_USB_PID,
            }
        )
    ports.sort(key=lambda item: str(item["device"]))
    return {
        "ok": True,
        "directive": "list_ports",
        "count": len(ports),
        "ports": ports,
        "mkp_usb_vid": MKP_USB_VID,
        "mkp_usb_pid": MKP_USB_PID,
    }


def _file_node_to_dict(node: FileNode, depth: int, max_depth: int, budget: int) -> tuple[dict[str, Any], int, bool]:
    rendered: dict[str, Any] = {
        "name": node.name,
        "path": node.path,
        "type": node.type,
        "size": node.size,
    }
    if node.displayName:
        rendered["displayName"] = node.displayName
    consumed = 1
    truncated = False
    children = node.contents or []
    if not children:
        rendered["contents"] = []
        return rendered, consumed, truncated
    if max_depth > 0 and depth >= max_depth:
        rendered["contents"] = []
        rendered["contents_truncated"] = True
        return rendered, consumed, True
    rendered_children: list[dict[str, Any]] = []
    for child in children:
        if consumed > budget:
            truncated = True
            break
        child_rendered, child_consumed, child_truncated = _file_node_to_dict(child, depth + 1, max_depth, budget)
        rendered_children.append(child_rendered)
        consumed += child_consumed
        truncated = truncated or child_truncated
    rendered["contents"] = rendered_children
    if truncated:
        rendered["contents_truncated"] = True
    return rendered, consumed, truncated


def impl_fs_list(state: "APIState", path: str, max_depth: int = -1, max_nodes: int = DEFAULT_MAX_NODES) -> dict[str, Any]:
    _require_serial(state)
    requested = (path or "").strip() or ROOT_DIR
    device_path = requested if requested.startswith("/") else compose_log_directory(requested)
    if max_nodes <= 0:
        max_nodes = DEFAULT_MAX_NODES
    filesystem = state.ctrl.list_dir(device_path, timeout=sync_timeout(state))
    root = getattr(filesystem, "rootDir", None)
    if root is None:
        return {
            "ok": True,
            "directive": "list_dir",
            "path": device_path,
            "rootDir": None,
            "count": 0,
            "truncated": False,
            "max_depth": max_depth,
            "max_nodes": max_nodes,
        }
    rendered, consumed, truncated = _file_node_to_dict(root, 0, max_depth, max_nodes)
    return {
        "ok": True,
        "directive": "list_dir",
        "path": device_path,
        "rootDir": rendered,
        "count": consumed,
        "truncated": truncated,
        "max_depth": max_depth,
        "max_nodes": max_nodes,
    }


def impl_macro_list(state: "APIState", limits: int = MAX_LIMITS, name: str = "") -> dict[str, Any]:
    """Mirror of ``GET /api/v1/directives/list`` including the 1..10 clamp."""
    from sqlalchemy import select

    if state.engine is None:
        raise RuntimeError("database is not initialized")
    limits = max(1, min(MAX_LIMITS, int(limits)))
    with state.SessionLocal() as session:
        stmt = select(MacroRecord).order_by(MacroRecord.created_at.desc()).limit(limits)
        filtered = (name or "").strip()
        if filtered:
            stmt = stmt.where(MacroRecord.name.like(f"%{filtered}%"))
        records = session.scalars(stmt).all()
        payload: dict[str, Any] = {
            "ok": True,
            "directive": "list",
            "limits": limits,
            "count": len(records),
            "records": [record.to_dict() for record in records],
        }
    if filtered:
        payload["name"] = filtered
    return payload


# ---------------------------------------------------------------------------
# P1: asynchronous recording (alog / astop / acancel) plus the replay snapshot
# ---------------------------------------------------------------------------
def impl_record_start(
    state: "APIState",
    log_name: str,
    width: int = 0,
    height: int = 0,
    start_x: int = -1,
    start_y: int = -1,
) -> dict[str, Any]:
    """Mirror of ``POST /api/v1/directives/alog``.

    ``start_x`` / ``start_y`` use ``-1`` for unset because MCP tool arguments have
    no ``None``; the endpoint models the same thing with an optional field. The
    endpoint then sends the clamped value, so unset becomes ``0`` here too.
    ``_screen_size`` is imported lazily so tests can pin the host screen size.
    """
    from ..server import _screen_size

    _require_serial(state)
    alog_id = uuid.uuid4().hex[:20]
    start_x_eff = start_x if start_x is not None and start_x >= 0 else 0
    start_y_eff = start_y if start_y is not None and start_y >= 0 else 0
    width_eff, height_eff = (width, height) if width > 0 and height > 0 else _screen_size()
    session = AlogSession(
        name=log_name,
        unique_id=alog_id,
        mkp_path=state.ctrl.compose_log_fullpath(alog_id),
        start_point_x=start_x_eff,
        start_point_y=start_y_eff,
        screen_width=width_eff,
        screen_height=height_eff,
        os=platform.system().lower() or os.name,
    )
    with state.alog_lock:
        if state.alog_running:
            raise StateConflictError("alog is already running")
        state.alog_running = True
        state.alog_started = False
        state.current_alog_id = alog_id
        state.current_alog = session
    try:
        state.ctrl.move_cursor(start_x_eff, start_y_eff)
        state.ctrl.alog(
            alog_id,
            LogOption(width=width_eff, height=height_eff, stposx=start_x_eff, stposy=start_y_eff),
            timeout=sync_timeout(state),
        )
    except Exception:
        # Same rollback as the endpoint: free the guard only while we still own it.
        with state.alog_lock:
            if state.current_alog_id == alog_id:
                state.alog_running = False
                state.alog_started = False
                state.current_alog_id = ""
                state.current_alog = None
        raise
    with state.alog_lock:
        if state.current_alog_id == alog_id:
            state.alog_started = True
    return {"ok": True, "directive": "alog", "id": alog_id, "log_name": log_name, "status": "started"}


def impl_record_stop(state: "APIState") -> dict[str, Any]:
    """Mirror of ``POST /api/v1/directives/astop`` including the persistence rules."""
    _require_serial(state)
    state.ctrl.astop(timeout=state.settings.async_directive_timeout_ms / 1000.0)
    with state.alog_lock:
        if not state.alog_running:
            return {"ok": True, "directive": "astop", "status": "The stop command has been sent."}
        stopped_id = state.current_alog_id
        stopped_started = state.alog_started
        stopped_session = state.current_alog
        state.alog_running = False
        state.alog_started = False
        state.current_alog_id = ""
        state.current_alog = None
    response: dict[str, Any] = {"ok": True, "directive": "astop", "id": stopped_id, "status": "stopped"}
    if stopped_session is not None and stopped_started:
        try:
            length = state.ctrl.atime(stopped_session.mkp_path, timeout=state.settings.db_timeout_ms / 1000.0)
        except Exception:
            length = LogLength()
        try:
            with state.SessionLocal() as db:
                record = MacroRecord(
                    name=stopped_session.name,
                    unique_id=stopped_session.unique_id,
                    mkp_path=stopped_session.mkp_path,
                    start_point_x=stopped_session.start_point_x,
                    start_point_y=stopped_session.start_point_y,
                    screen_width=stopped_session.screen_width,
                    screen_height=stopped_session.screen_height,
                    os=stopped_session.os,
                    seconds=length.seconds,
                    milliseconds=length.milliseconds,
                )
                db.add(record)
                db.commit()
                db.refresh(record)
                response["persisted"] = True
                response["macro_record_id"] = record.id
        except Exception as exc:
            # Leaving the session rolled the failed transaction back already.
            response["persisted"] = False
            response["persist_error"] = str(exc)
    elif stopped_session is not None:
        response["persisted"] = False
        response["persist_error"] = "alog session was not fully started"
    else:
        response["persisted"] = False
        response["persist_error"] = "missing alog session state"
    return response


def impl_cancel(state: "APIState") -> dict[str, Any]:
    """Mirror of ``POST /api/v1/directives/acancel``.

    The endpoint clears the replay window only, so a recording keeps its guard and
    ``mkp_record_stop`` stays required after cancelling during a recording.
    """
    _require_serial(state)
    state.ctrl.cancel(timeout=state.settings.async_directive_timeout_ms / 1000.0)
    with state.replay_lock:
        replay_id = state.current_replay_id
        was_running = state.replay_running
        state.reset_replay_state_locked()
    return {
        "ok": True,
        "directive": "acancel",
        "id": replay_id,
        "was_running": was_running,
        "status": "cancel_sent",
    }


def impl_replay_status(state: "APIState") -> dict[str, Any]:
    """Mirror of ``GET /api/v1/directives/replay/status``; sends no directive."""
    return {"ok": True, "directive": "replay_status", "replay": jsonable(state.snapshot_replay_state())}


# ---------------------------------------------------------------------------
# P2: replay, destructive cleanup, input injection
# ---------------------------------------------------------------------------
# One tool call may block for at most 120s; 15s covers the default replay
# window, and the poll floor keeps progress notifications useful without
# flooding the wire.
REPLAY_WAIT_DEFAULT_TIMEOUT_MS = 15_000
REPLAY_WAIT_MAX_TIMEOUT_MS = 120_000
REPLAY_WAIT_DEFAULT_POLL_MS = 250
REPLAY_WAIT_MIN_POLL_MS = 50
REPLAY_WAIT_MAX_POLL_MS = 2_000

# ``m10`` button masks exactly as the directive documents them. Mask ``0`` means
# "release every button", which this surface exposes as ``action=release``
# instead of accepting a magic number.
MOUSE_ACTIONS = ("move", "wheel", "button", "release")
MOUSE_BUTTON_MASKS = (1, 2, 3, 4, 8, 16)
KEY_ACTIONS = ("tap", "down", "up", "release_all")


def _require_action(action: str, allowed: tuple[str, ...], directive: str) -> str:
    """Validate an action keyword; shared by ``mkp_mouse`` and ``mkp_key``.

    Case is normalised because the agent types English prose, not C identifiers.
    An unknown action is a caller bug, so it names the accepted set instead of
    silently sending nothing.
    """
    kind = (action or "").strip().lower()
    if kind not in allowed:
        raise RuntimeError(f"unknown {directive} action {action!r}; use one of {', '.join(allowed)}")
    return kind


def impl_replay_start(state: "APIState", record_id: str) -> dict[str, Any]:
    """Mirror of ``POST /api/v1/directives/aplay/{record_id}``.

    Guards run in endpoint order: database, replay window, record lookup, cursor
    warp, then ``aplay``. Two deliberate differences from the endpoint: the HTTP
    layer turns a device failure into ``500`` while MCP keeps the original
    exception so the agent reads the SDK message verbatim, and the record session
    stays open across the device call because the endpoint holds its
    ``Depends(get_db)`` session for the whole request.
    """
    from sqlalchemy import select

    from ..server import _release_replay_state

    _require_serial(state)
    if state.engine is None:
        raise RuntimeError("database is not initialized")
    with state.replay_lock:
        if state.replay_running:
            blocking, remaining = state.is_replay_blocking_locked(datetime.now(UTC), "")
            if blocking:
                raise StateConflictError(
                    "replay is already running",
                    retry_after_seconds=int(remaining.total_seconds()) + 1,
                    estimated_done_at=jsonable(state.replay_done_at),
                    release_after=jsonable(state.replay_release_at),
                )
            state.reset_replay_state_locked()
    replay_id = (record_id or "").strip()
    if not replay_id:
        raise RuntimeError("missing record id")
    with state.SessionLocal() as db:
        record = db.scalar(select(MacroRecord).where(MacroRecord.unique_id == replay_id))
        if record is None:
            raise RuntimeError("record not found")
        mkp_path = record.mkp_path
        state.ctrl.move_cursor(
            record.start_point_x if record.start_point_x >= 0 else 0,
            record.start_point_y if record.start_point_y >= 0 else 0,
        )
        # ``aplay`` is fire-and-forget on the port itself, so nothing here waits
        # for the device to finish; the estimated window below is the only clock.
        state.sfport.start_replaying(mkp_path, -1)
        started_at = datetime.now(UTC)
        done_at, release_after = state.replay_window_for_record(record, started_at)
    with state.replay_lock:
        state.replay_running = True
        state.current_replay_id = replay_id
        state.replay_started_at = started_at
        state.replay_done_at = done_at
        state.replay_release_at = release_after
        if state.replay_timer is not None:
            state.replay_timer.cancel()
        delay_seconds = max((release_after - datetime.now(UTC)).total_seconds(), 0.0)
        timer = threading.Timer(delay_seconds, _release_replay_state, args=(state, replay_id))
        timer.daemon = True
        state.replay_timer = timer
        timer.start()
    return {
        "ok": True,
        "directive": "aplay",
        "id": replay_id,
        "mkp_path": mkp_path,
        "status": "started",
        "estimated_done_at": jsonable(done_at),
        "release_after": jsonable(release_after),
    }


def replay_window_remaining(state: "APIState") -> tuple[bool, int]:
    """Whether a replay still blocks the device and how long that lasts.

    Pure state read - no directive, safe to poll. ``server.mkp_replay_wait`` owns
    the loop because progress reporting needs the protocol event loop; keeping
    this here leaves the polling policy testable without one.
    """
    snapshot = state.snapshot_replay_state()
    remaining_ms = int((snapshot.get("retry_after_seconds") or 0) * 1000)
    return bool(snapshot.get("active")), remaining_ms


def replay_wait_clamp(timeout_ms: int, poll_ms: int) -> tuple[int, int]:
    """Bound the wait budget; a negative timeout degrades to a state report."""
    timeout = max(0, min(REPLAY_WAIT_MAX_TIMEOUT_MS, int(timeout_ms)))
    poll = max(REPLAY_WAIT_MIN_POLL_MS, min(REPLAY_WAIT_MAX_POLL_MS, int(poll_ms)))
    return timeout, poll


def impl_replay_wait(
    state: "APIState",
    *,
    waited_ms: int,
    timed_out: bool,
    timeout_ms: int,
    poll_ms: int,
) -> dict[str, Any]:
    """Answer for ``mkp_replay_wait`` once the wait loop in ``server.py`` ends.

    There is no replay-progress directive, so ``completed`` means "the estimated
    window closed" - the same definition ``retry_after_seconds`` uses. Timing out
    is a normal outcome, not a failure: the estimate can be short of a long real
    replay, so the envelope stays ``ok: true`` and carries the fresh window.
    """
    return {
        "ok": True,
        "directive": "replay_wait",
        "completed": not timed_out,
        "timed_out": timed_out,
        "waited_ms": waited_ms,
        "timeout_ms": timeout_ms,
        "poll_ms": poll_ms,
        "replay": jsonable(state.snapshot_replay_state()),
    }


def _require_device_path(path: str, root: str) -> str:
    """Reject a blank destructive path.

    ``mkp_fs_list`` answers a blank path with the working-directory root because
    reading the root is harmless. For ``delete_file`` and ``clean_dir`` the same
    default would be a device-wide wipe, so an omitted argument is an error here
    while an explicit absolute root stays allowed.
    """
    requested = (path or "").strip()
    if not requested:
        raise RuntimeError(f"path is required; a blank path would target the {root} root")
    return requested


def impl_fs_delete(state: "APIState", path: str) -> dict[str, Any]:
    """Mirror of the SDK ``delete_file`` helper; no HTTP endpoint exists.

    The SDK composes the full path itself (adding ``.log``), so the handler
    composes it once as well and echoes the composed value: what the agent sees
    is what reaches the device.
    """
    _require_serial(state)
    target = compose_log_fullpath(_require_device_path(path, ROOT_DIR))
    state.ctrl.delete_file(target, timeout=sync_timeout(state))
    return {"ok": True, "directive": "delete_file", "path": target, "status": "deleted"}


def impl_fs_clean(state: "APIState", path: str) -> dict[str, Any]:
    """Mirror of the SDK ``clean_dir`` helper; no HTTP endpoint exists.

    Unlike ``delete_file`` the SDK does not compose for ``clean_dir``, so the
    relative-path expansion used by ``mkp_fs_list`` is applied here to keep one
    rule for "device path" across the surface.
    """
    _require_serial(state)
    requested = _require_device_path(path, ROOT_DIR)
    target = requested if requested.startswith("/") else compose_log_directory(requested)
    state.ctrl.clean_dir(target, timeout=sync_timeout(state))
    return {"ok": True, "directive": "clean_dir", "path": target, "status": "cleaned"}


def impl_mouse(
    state: "APIState",
    action: str,
    x: int = 0,
    y: int = 0,
    wheel: int = 0,
    button: int = 1,
) -> dict[str, Any]:
    """Send one ``m10`` injection, mirroring ``python/examples/m10.py``.

    ``action`` picks the knobs that are set: sending only the knobs it names keeps
    an accidental ``x`` from turning a button click into a drag. ``x`` / ``y`` /
    ``wheel`` are relative deltas, so there is no absolute position to report and
    a zero delta would send a no-op. The directive has no structured output:
    ``with_sync_ignore_output(True)`` waits for the device ack, which is the only
    error signal available, so ``ok: true`` means "acknowledged", not "the host
    reacted as expected".
    """
    _require_serial(state)
    kind = _require_action(action, MOUSE_ACTIONS, "m10")
    option = M10Option().with_sync_ignore_output(True)
    if kind == "release":
        mouse_release_all(state.sfport, option)
        return {"ok": True, "directive": "m10", "action": kind, "status": "sent"}
    sent: dict[str, Any] = {}
    if kind == "move":
        if not x and not y:
            raise RuntimeError("m10 move needs a non-zero x or y; a zero delta would send nothing")
        if x:
            option.set_x(x)
            sent["x"] = x
        if y:
            option.set_y(y)
            sent["y"] = y
    elif kind == "wheel":
        if not wheel:
            raise RuntimeError("m10 wheel needs a non-zero wheel delta")
        option.set_wheel(wheel)
        sent["wheel"] = wheel
    else:
        if button not in MOUSE_BUTTON_MASKS:
            masks = ", ".join(str(mask) for mask in MOUSE_BUTTON_MASKS)
            raise RuntimeError(f"unknown m10 button mask {button}; use one of {masks} or action=release")
        option.set_button(button)
        sent["button"] = button
    state.sfport.mouse10(option)
    return {"ok": True, "directive": "m10", "action": kind, **sent, "status": "sent"}


def _pressed_caches() -> tuple[list[str], list[str]]:
    """Snapshot the process-global pressed-key cache maintained by KpadOption.

    ``models`` exposes a reset helper but no getter, so the cache is read
    directly. It answers the one question an agent cannot otherwise ask after a
    ``down``: is a modifier still held inside this server process?
    """
    from .. import models

    return list(models._pressed_mod_keys), list(models._pressed_keys)


def impl_key(state: "APIState", action: str, key: str = "", keys: str = "") -> dict[str, Any]:
    """Send one ``kpad`` injection, mirroring ``python/examples/kpad.py``.

    ``tap`` presses and releases a combination; ``keys`` is whitespace separated
    and wins over ``key`` so that ``MOD_LCTRL S`` survives one string argument.
    ``tap`` builds the option directly instead of using ``key_tap`` because
    ``key_tap`` re-uses one option object and lets the module-level pressed-key
    cache drift from what the device actually holds.

    That cache is process-global SDK state: ``down`` and ``up`` only pair correctly
    through this server process, and ``release_all`` is the documented recovery
    from a stuck modifier. An unknown key name raises while building the wire
    fragment, before anything is sent and before the cache is committed.
    """
    _require_serial(state)
    kind = _require_action(action, KEY_ACTIONS, "kpad")
    option = KpadOption().with_sync_ignore_output(True)
    if kind == "release_all":
        keypad_release_all(state.sfport, option)
        held_mod, held = _pressed_caches()
        return {"ok": True, "directive": "kpad", "action": kind, "status": "sent", "held_keys": held_mod + held}
    combination = [part for part in (keys or "").split() if part] or ([key.strip()] if key.strip() else [])
    if kind == "tap":
        if not combination:
            raise RuntimeError("kpad tap needs key or keys; nothing would be sent")
        option.with_keys(combination)
        option.with_auto_release()
        state.sfport.keypad(option)
    else:
        if len(combination) != 1:
            raise RuntimeError(f"kpad {kind} needs exactly one key; got {len(combination)}")
        if kind == "down":
            key_down(state.sfport, combination[0], option)
        else:
            key_up(state.sfport, combination[0], option)
    held_mod, held = _pressed_caches()
    response: dict[str, Any] = {
        "ok": True,
        "directive": "kpad",
        "action": kind,
        "keys": " ".join(normalize_kpad_key(name) for name in combination),
        "status": "sent",
    }
    if kind != "tap":
        # Reporting what the process now believes is held is the only way an agent
        # can tell a modifier is still down after a failed pairing.
        response["held_keys"] = held_mod + held
    return response


# ---------------------------------------------------------------------------
# P3: record-store delete (the record twin of the P2 device-file cleanup)
# ---------------------------------------------------------------------------
def impl_record_delete(state: "APIState", record_id: str) -> dict[str, Any]:
    """Mirror of ``DELETE /api/v1/directives/records/{record_id}``.

    Guards run in endpoint order: record store, id, lookup, replay window, then
    the device file, then the row. The order is the contract: the device file
    goes first and the row only follows a successful device call, so a closed
    port or a device error leaves the recording listed rather than orphaning a
    file. HTTP answers those two failures with ``500``; MCP carries the same
    message in the envelope, which is why there is no ``_require_serial`` here -
    a row without a device path is deletable with no device at all, exactly as
    on the endpoint.
    """
    from sqlalchemy import select

    if state.engine is None:
        raise RuntimeError("database is not initialized")
    wanted = (record_id or "").strip()
    if not wanted:
        raise RuntimeError("missing record id")
    with state.SessionLocal() as db:
        record = db.scalar(select(MacroRecord).where(MacroRecord.unique_id == wanted))
        if record is None:
            raise RuntimeError("record not found")
        with state.replay_lock:
            blocking, remaining = state.is_replay_blocking_locked(datetime.now(UTC), record.unique_id)
        if blocking:
            # The endpoint only adds the hint while the window is still open, and
            # StateConflictError drops a None extra, so the two shapes agree.
            raise StateConflictError(
                "record is currently being replayed",
                retry_after_seconds=int(remaining.total_seconds()) + 1 if remaining > timedelta(0) else None,
            )
        response: dict[str, Any] = {"ok": True, "directive": "record_delete", "id": record.unique_id}
        if record.mkp_path:
            state.ctrl.delete_file(record.mkp_path, timeout=sync_timeout(state))
            response["file_deleted"] = True
        db.delete(record)
        db.commit()
    return response


# ---------------------------------------------------------------------------
# P4: file transfer, log conversion, Wi-Fi, link info
# ---------------------------------------------------------------------------
# The SDK examples hand the slow directives 30 seconds instead of the 10s sync
# default: a transfer crosses the file server and an association crosses the radio
# rather than the serial link. The tools keep that floor and never go below the
# operator setting, so MKP_SYNC_DIRECTIVE_TIMEOUT_MS above 30000 is how a caller
# budgets a legitimately large file.
EXTENDED_TIMEOUT_MS = 30_000

# ``wifi_auto`` takes exactly two values plus the query default, and the SDK only
# checks them inside the directive helper. Validating here keeps the rejection a
# tool-level message that names the accepted set.
WIFI_AUTO_STATES = ("", "0", "1")


def extended_timeout(state: "APIState") -> float:
    """Timeout for the directives the examples give 30 seconds instead of 10."""
    return max(sync_timeout(state), EXTENDED_TIMEOUT_MS / 1000.0)


def _require_wire_argument(value: str, tool: str, argument: str) -> str:
    """Return a non-blank argument, rejecting whitespace before it reaches the wire.

    A blank path is rejected for the same reason the destructive tools reject one:
    the caller meant a specific file and sending nothing is not that file. Whitespace
    inside the value is rejected too because the directive line is space-separated,
    so ``aget my file.log`` would arrive as two arguments - a silent truncation is
    worse than an error. Neither message echoes the value, which is what lets
    ``mkp_wifi_join`` use this for a credential.
    """
    requested = (value or "").strip()
    if not requested:
        raise RuntimeError(f"{tool} requires {argument}")
    if any(character.isspace() for character in requested):
        raise RuntimeError(
            f"{tool} {argument} must not contain whitespace: the directive line is "
            f"space-separated, so the value cannot be sent"
        )
    return requested


def _redacted(exc: BaseException, secrets: tuple[str, ...]) -> BaseException:
    """Copy of ``exc`` with every secret replaced, ready to raise instead of ``exc``.

    A Wi-Fi password reaches an exception three ways: the SDK timeout message embeds
    the whole directive line, the diagnostic notes embed a preview of the raw serial
    buffer (which echoes the command), and a payload mapping can carry message text.
    All three are scrubbed here so ``server._error_envelope``, the server log and the
    ``ctx.warning`` text never see the original object. The caller raises the clone
    outside its ``except`` block, so the unredacted original does not survive as
    ``__context__`` either.

    Cloning keeps ``type(exc).__name__`` - the machine-readable half of the failure
    envelope - which is why this rebuilds instead of wrapping.
    """
    scrub_values = sorted({secret for secret in secrets if secret}, key=len, reverse=True)

    def scrub(text: str) -> str:
        out = text or ""
        for secret in scrub_values:
            out = out.replace(secret, REDACTED_SECRET)
        return out

    message = scrub(str(exc))
    try:
        clone: BaseException = type(exc)(message)
    except Exception:  # noqa: BLE001 - exception types without a str constructor
        clone = RuntimeError(message)
    clone.__notes__ = [scrub(str(note)) for note in getattr(exc, "__notes__", []) or []]
    payload = getattr(exc, "payload", None)
    if isinstance(payload, dict):
        clone.payload = {
            key: (scrub(value) if isinstance(value, str) else value) for key, value in payload.items()
        }
    return clone


def impl_file_get(state: "APIState", path: str) -> dict[str, Any]:
    """Send ``aget``: pull one file from the file server into the device.

    ``path`` addresses the **file server**, not the device: it is relative to the
    ``mkp-file-server`` root and is sent verbatim, unlike ``mkp_fs_list``, which
    expands a relative path under ``/eMMC/applog``. The device fetches it from the
    base URL currently set by ``mkp_http_base``, so both a reachable file server and
    a matching base URL are preconditions this tool cannot check for you.

    The parser only accepts a reply containing ``GET status=200``, so ``status`` is
    that device line; anything else (``error code``, ``server returned status``,
    another status code) raises and surfaces through the failure envelope. File
    bytes never travel over MCP - the envelope carries paths and the device line.
    """
    _require_serial(state)
    wanted = _require_wire_argument(path, "mkp_file_get", "path")
    status = state.ctrl.aupload_to_mkp(AGetOption(filepath=wanted), timeout=extended_timeout(state))
    return {"ok": True, "directive": "aget", "path": wanted, "status": status}


def impl_file_put(state: "APIState", path: str) -> dict[str, Any]:
    """Send ``aput``: upload one device file to the file server.

    ``path`` addresses the **device** this time (``/eMMC/applog/demo.log``) and is
    sent verbatim; where the file lands on the server is the file server's root
    policy, not this tool's. The parser accepts only a reply containing
    ``Upload OK``, so ``status`` is that line and an unreadable device file
    (``failed to open file``) arrives as a failure envelope.
    """
    _require_serial(state)
    wanted = _require_wire_argument(path, "mkp_file_put", "path")
    status = state.ctrl.adownload_from_mkp(APutOption(filepath=wanted), timeout=extended_timeout(state))
    return {"ok": True, "directive": "aput", "path": wanted, "status": status}


def impl_log_dump(
    state: "APIState",
    log_path: str,
    output_path: str,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Send ``adumj`` and write the converted JSON to a **host** file.

    The device replies with the whole action dump over the serial link, and a dump
    of a long recording is megabytes of events: inlining it would blow the agent
    context window, which is the one thing this surface bounds everywhere else. So
    ``events`` never appear in the envelope - the JSON goes to ``output_path`` on the
    machine running this server (parents are created, the path is not jailed to any
    directory) and the envelope reports where and how much.

    ``overwrite`` exists to keep the ``mutate`` annotation honest: an existing host
    file is refused rather than silently replaced, and the device is only asked for
    the dump once the write is actually allowed to happen. ``meta`` is echoed because
    it is small and it is what an action-JSON consumer needs first.
    """
    _require_serial(state)
    target = _require_wire_argument(log_path, "mkp_log_dump", "log_path")
    requested_output = (output_path or "").strip()
    if not requested_output:
        raise RuntimeError("mkp_log_dump requires output_path; it is the host file the JSON is written to")
    destination = Path(requested_output).expanduser()
    if destination.exists() and not overwrite:
        raise RuntimeError(
            f"mkp_log_dump would replace the existing host file {destination}; "
            f"pass overwrite=true or choose another output_path"
        )
    dump = state.ctrl.adumj(target, timeout=extended_timeout(state))
    rendered = jsonable(asdict(dump))
    payload = json.dumps(rendered, ensure_ascii=False, indent=2)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n" keeps the byte count in the envelope honest: the default text mode
    # would translate every newline to CRLF on Windows and the file would be larger
    # than the bytes it claims, which breaks any caller that hashes or resumes on size.
    destination.write_text(payload, encoding="utf-8", newline="\n")
    events = rendered.get("events") or []
    return {
        "ok": True,
        "directive": "adumj",
        "path": target,
        "output_path": str(destination),
        "bytes": len(payload.encode("utf-8")),
        "event_count": len(events),
        "format": rendered.get("format", ""),
        "version": rendered.get("version", ""),
        "meta": rendered.get("meta") or {},
    }


def impl_json_to_log(state: "APIState", json_path: str, output_log_path: str) -> dict[str, Any]:
    """Send ``ajson2log``: convert an action JSON on the device back into a log.

    Both arguments address the **device** filesystem and both are required; the
    conversion is the inverse of ``mkp_log_dump`` but there is no host leg at all,
    so nothing is written on this machine. The device line is echoed as ``status``
    because the directive has no structured reply, and an empty reply is a parse
    failure rather than a success.
    """
    _require_serial(state)
    source = _require_wire_argument(json_path, "mkp_json_to_log", "json_path")
    target = _require_wire_argument(output_log_path, "mkp_json_to_log", "output_log_path")
    status = state.ctrl.ajson2log(
        AJSON2LogOption(jsonpath=source, outputlogpath=target),
        timeout=extended_timeout(state),
    )
    return {
        "ok": True,
        "directive": "ajson2log",
        "json_path": source,
        "output_log_path": target,
        "status": status,
    }


def impl_wifi_join(state: "APIState", ssid: str = "", password: str = "") -> dict[str, Any]:
    """Send ``join`` with a credential that must never come back.

    Sending nothing queries the saved state; ssid and password go together, mirroring
    ``python/examples/directives/join.py``, because a half credential cannot be put on
    the wire.

    The password is the only argument on this surface that is never echoed: not in the
    envelope, not in ``notes``, not in ``hint``, not in the server log. Three vectors
    are closed for that. ``register_secret`` keeps the plaintext out of the serial
    debug capture the SDK writes on a timeout or parse failure and out of the in-flight
    directive name in ``mkp_status``; ``_redacted`` scrubs the exception object itself,
    which is the only way to clean the timeout message that already embeds the
    directive line; and the reply is not a vector to begin with, because the parser
    reduces it to ``connected`` or ``connecting``. What is left is the ssid, which
    stays visible because an agent needs it to know which network failed.
    """
    _require_serial(state)
    network = ssid or ""
    secret = password or ""
    if bool(network) != bool(secret):
        raise RuntimeError(
            "mkp_wifi_join needs ssid and password together; send neither to query the saved state"
        )
    if not network:
        status = state.ctrl.join(timeout=extended_timeout(state))
        return {"ok": True, "directive": "join", "mode": "query", "status": status}
    for argument, value in (("ssid", network), ("password", secret)):
        if not value.strip():
            raise RuntimeError(f"mkp_wifi_join requires {argument}")
        if any(character.isspace() for character in value):
            raise RuntimeError(
                f"mkp_wifi_join {argument} must not contain whitespace: the directive line "
                f"is space-separated, so the value cannot be sent"
            )
    register = getattr(state.sfport, "register_secret", None)
    unregister = getattr(state.sfport, "unregister_secret", None)
    guarded = callable(register) and callable(unregister)
    if guarded:
        register(secret)
    failure: BaseException | None = None
    status = ""
    try:
        status = state.ctrl.join(JoinOption(ssid=network, password=secret), timeout=extended_timeout(state))
    except Exception as exc:  # noqa: BLE001 - scrubbed and re-raised below, never swallowed
        failure = _redacted(exc, (secret,))
    finally:
        if guarded:
            unregister(secret)
    if failure is not None:
        # Raised outside the except block on purpose: chaining would keep the
        # unredacted exception alive next to the scrubbed copy.
        raise failure
    return {"ok": True, "directive": "join", "mode": "join", "ssid": network, "status": status}


def impl_wifi_auto(state: "APIState", auto_state: str = "") -> dict[str, Any]:
    """Send ``wifi_auto`` to query or set the auto-connect flag.

    An empty argument queries; ``1`` and ``0`` enable and disable, which is the whole
    accepted set (the SDK refuses anything else inside the directive helper, and
    validating here keeps the rejection a tool message naming the set). ``mode`` says
    which call was made, because the reply vocabulary differs from the argument
    vocabulary: the device answers ``auto: on`` and the parser reduces that to
    ``on`` / ``off``. An empty ``state`` in the envelope means the device acknowledged
    without echoing the flag, so verify with a query call.
    """
    _require_serial(state)
    setting = (auto_state or "").strip()
    if setting not in WIFI_AUTO_STATES:
        raise RuntimeError(
            f"unknown wifi_auto state {setting!r}; use 1 to enable, 0 to disable, "
            f"or an empty string to query"
        )
    option = WifiAutoOption(state=setting) if setting else None
    answer = state.ctrl.wifi_auto(option, timeout=extended_timeout(state))
    return {
        "ok": True,
        "directive": "wifi_auto",
        "mode": "set" if option else "query",
        "state": answer,
    }


def impl_http_base(state: "APIState", url: str = "") -> dict[str, Any]:
    """Send ``ahttpbase`` to query or set the file-service base URL.

    An empty argument queries. Setting it is what makes ``mkp_file_get`` /
    ``mkp_file_put`` / ``mkp_json_to_log`` work at all: the device posts and pulls
    against this base URL, so it has to point at a reachable ``mkp-file-server`` from
    the device side, not from this host. The reply is echoed as ``ahttpbase`` - the
    current value after a set, which is how the caller verifies the change - and it is
    never treated as a secret.
    """
    _require_serial(state)
    wanted = (url or "").strip()
    if wanted and any(character.isspace() for character in wanted):
        raise RuntimeError("mkp_http_base url must not contain whitespace; the directive line is space-separated")
    option = AHTTPBaseOption(url=wanted) if wanted else None
    base = state.ctrl.ahttpbase(option, timeout=sync_timeout(state))
    return {
        "ok": True,
        "directive": "ahttpbase",
        "mode": "set" if option else "query",
        "ahttpbase": base.ahttpbase,
    }


def impl_alive(state: "APIState") -> dict[str, Any]:
    """Send ``alive`` and report the firmware heartbeat.

    ``mkp_status`` answers whether this server process has a link; ``alive`` answers
    whether the firmware is awake enough to reply with its own clock, which is the
    cheaper liveness probe and the one that survives a stuck read loop. The payload is
    the heartbeat object as the SDK models it, so the key stays ``timetamp`` - the
    misspelling is the wire key, and renaming it here would be drift.
    """
    _require_serial(state)
    heartbeat = state.ctrl.alive(timeout=sync_timeout(state))
    return {"ok": True, "directive": "alive", "heartbeat": jsonable(asdict(heartbeat))}


def impl_log_info(state: "APIState", path: str) -> dict[str, Any]:
    """Send ``ainsp`` for the header of one device log.

    ``path`` is sent verbatim and there is no default: the SDK would send a bare
    ``ainsp `` for an empty argument, and a device-side error is a worse answer than
    an error naming the missing argument. The envelope carries the parsed header -
    duration, screen size and start position - which is what a caller needs before
    deciding whether a recording is worth replaying at all.
    """
    _require_serial(state)
    target = _require_wire_argument(path, "mkp_log_info", "path")
    info = state.ctrl.ainspect(target, timeout=sync_timeout(state))
    return {"ok": True, "directive": "ainsp", "path": target, "log": jsonable(asdict(info))}
