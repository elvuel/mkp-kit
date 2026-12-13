"""MCP server entry point for AI agents.

Twenty-six tools and two resources: P0 is read-only, P1 adds asynchronous
recording, P2 adds replay, destructive cleanup and input injection, P3 adds the
record-store delete, and P4 closes the transfer, conversion and link group
(`aget` / `aput` / `adumj` / `ajson2log` / `join` / `wifi_auto` /
`ahttpbase` / `alive` / `ainsp`). Everything
that touches the device runs through
:mod:`mkp_python.mcp_server.handlers`, on a worker thread,
against the same :class:`mkp_python.server.APIState` the HTTP server uses, so the
serial lock, recording session state and macro table are never duplicated.

``mkp_replay_wait`` is the single exception to the one-call-one-handler shape:
polling for progress needs the protocol event loop, so its loop lives here and
only the answer comes from ``handlers.impl_replay_wait``.

Run it with ``mkp-mcp`` (stdio) or ``python -m mkp_python.mcp_server.server``.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import anyio

from ..server import APP_VERSION, APIState, Settings, load_settings
from ._compat import SDK_MAJOR, callable_kwargs, Context, MCPServer, tool_annotations
from .handlers import (
    DEFAULT_MAX_NODES,
    REPLAY_WAIT_DEFAULT_POLL_MS,
    REPLAY_WAIT_DEFAULT_TIMEOUT_MS,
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
    jsonable,
    replay_wait_clamp,
    replay_window_remaining,
)
from .spec import (
    DESTRUCTIVE,
    INSTRUCTIONS,
    MUTATE,
    READ_ONLY,
    RESOURCE_SPECS,
    SERVER_DESCRIPTION,
    SERVER_NAME,
    SERVER_TITLE,
    ToolSpec,
    spec_as_dict,
    tool_spec,
)

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

DOCS_DIR_ENV = "MKP_DOCS_DIR"
DIRECTIVES_FALLBACK = (
    "directives.md is not reachable from this server process. Set {env} to the directory that "
    "holds directives.md (repository root when running from a checkout) and call this resource "
    "again. Until then rely on the tool descriptions."
)


# Tool annotations are the only place a client decides whether a call needs user
# confirmation, so the mapping is explicit per kind instead of a default.
_ANNOTATION_FLAGS: dict[str, dict[str, bool]] = {
    READ_ONLY: {"read_only": True, "destructive": False, "idempotent": True},
    MUTATE: {"read_only": False, "destructive": False, "idempotent": False},
    DESTRUCTIVE: {"read_only": False, "destructive": True, "idempotent": False},
}


def _annotations_for(spec: ToolSpec) -> Any:
    try:
        flags = _ANNOTATION_FLAGS[spec.annotation]
    except KeyError:  # pragma: no cover - guards spec/handler drift
        raise KeyError(f"unhandled annotation kind {spec.annotation}") from None
    return tool_annotations(open_world=spec.open_world, **flags)


def _error_envelope(name: str, exc: BaseException) -> dict[str, Any]:
    """Failure envelope: HTTP-shaped ``error`` plus the SDK's diagnostic notes.

    An exception may carry a ``payload`` mapping. That is how a conflict keeps the
    retry hints an HTTP ``409`` body would have carried (``retry_after_seconds``,
    ``estimated_done_at``, ``release_after``) in a protocol with no status codes.
    """
    payload: dict[str, Any] = {"ok": False, "directive": name, "error": str(exc) or type(exc).__name__}
    payload["error_type"] = type(exc).__name__
    extra = getattr(exc, "payload", None)
    if isinstance(extra, dict):
        payload.update({key: jsonable(value) for key, value in extra.items() if value is not None})
    notes = [str(note) for note in getattr(exc, "__notes__", []) or []]
    if notes:
        payload["notes"] = notes
    hint = _hint_for(exc)
    if hint:
        payload["hint"] = hint
    return payload


def _hint_for(exc: BaseException) -> str:
    message = str(exc)
    if "timeout" in message.lower():
        return (
            "The device did not answer in time. Check the serial link with mkp_status and "
            "mkp_list_ports, and raise MKP_SYNC_DIRECTIVE_TIMEOUT_MS if the operation is legitimately slow."
        )
    if "not open" in message:
        return "The serial port is closed. Reopen the session or pin MKP_SF_PORT to a device from mkp_list_ports."
    if "sync mode" in message or "enable sync" in message:
        return "This build requires synchronous directive output; check the server serial configuration."
    if "auto-detect" in message:
        return "No MKP device was auto-detected. List ports and pin MKP_SF_PORT."
    if "unknown key name" in message:
        return (
            "kpad key names come from the SDK key table: A, S, 1 for literals, "
            "ENTER / TAB / SPACE for named keys, MOD_LCTRL / MOD_LSHIFT for modifiers. "
            "Free-form text is not typed character by character."
        )
    return ""


async def _failure(ctx: Context, name: str, exc: BaseException) -> dict[str, Any]:
    """Log one tool failure and convert it to the in-envelope shape.

    Shared by :func:`_run_tool` and by the tool with a hand-written wait loop, so
    a failure cannot escape as a protocol error from either path.
    """
    logger.warning("mkp tool %s failed: %s: %s", name, type(exc).__name__, exc)
    warn = getattr(ctx, "warning", None)
    if callable(warn):
        with contextlib.suppress(Exception):
            await warn(f"mkp tool {name} failed: {exc}")
    return _error_envelope(name, exc)


async def _report_progress(ctx: Context, *, progress: float, total: float, message: str) -> None:
    """Send an MCP progress notification when the caller passed a progressToken.

    ``Context.report_progress`` is a no-op without a token, and the message kwarg
    has been renamed between SDK majors, so ``callable_kwargs`` keeps whichever
    the installed version accepts. A notification is never worth failing a tool
    call for, so problems here are swallowed on purpose.
    """
    report = getattr(ctx, "report_progress", None)
    if not callable(report):
        return
    with contextlib.suppress(Exception):
        await report(**callable_kwargs(report, progress=progress, total=total, message=message, progress_message=message))


async def _run_tool(ctx: Context, name: str, handler: Callable[[APIState], dict[str, Any]]) -> dict[str, Any]:
    state = ctx.request_context.lifespan_context
    try:
        # The SDK is blocking serial I/O guarded by threading locks; keep it off the event loop.
        return await anyio.to_thread.run_sync(functools.partial(handler, state))
    except Exception as exc:  # noqa: BLE001 - tools report failures in-envelope, never crash the session
        return await _failure(ctx, name, exc)


def _directives_doc() -> str:
    candidates: list[Path] = []
    env_dir = os.getenv(DOCS_DIR_ENV, "").strip()
    if env_dir:
        candidates.append(Path(env_dir) / "directives.md")
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "AGENTS.md").is_file():
            candidates.append(parent / "directives.md")
            break
    for candidate in candidates:
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    return DIRECTIVES_FALLBACK.format(env=DOCS_DIR_ENV)


def _open_state(settings: Settings) -> APIState:
    """Build the shared state, degrading instead of dying when the port is unreachable.

    An MCP server is registered once in an agent config and started by that agent, so
    a device that is unplugged, powered off, or held by another process must not leave
    the agent with a dead process and no protocol answer. The documented contract is
    the other way round: ``mkp_status`` reports ``degraded``, ``mkp_list_ports`` still
    answers, and every device tool returns the failure envelope with the configured-port
    hint. That only works when the server survives startup, so the serial open is
    retried with ``initialize_serial=False`` and the reason goes to stderr.

    The HTTP server keeps its fail-fast ``APIState(settings)``; only this agent-facing
    surface degrades. A state that cannot be built at all - no usable database - still
    raises, because there is then no envelope to answer with.
    """
    try:
        return APIState(settings)
    except Exception as exc:
        logger.warning(
            "startup: serial port %s could not be opened (%s: %s); continuing with a closed port, "
            "device tools answer failure envelopes until MKP_SF_PORT points at a reachable device",
            settings.sf_port or "<auto-detected>",
            type(exc).__name__,
            exc,
        )
        return APIState(settings, initialize_serial=False)


def create_mcp_server(settings: Settings | None = None, state: APIState | None = None) -> MCPServer:
    """Build the MCP server.

    ``state`` is an escape hatch for tests and for embedding the server next to a
    running HTTP server: when provided, the lifespan neither opens a serial port
    nor creates a database engine, and it does not close what it did not own.
    """
    effective_settings = settings or load_settings()

    @contextlib.asynccontextmanager
    async def lifespan(server: MCPServer) -> AsyncIterator[APIState]:
        if state is not None:
            yield state
            return
        owned = _open_state(effective_settings)
        try:
            yield owned
        finally:
            owned.close()

    app = MCPServer(
        **callable_kwargs(
            MCPServer.__init__,
            name=SERVER_NAME,
            title=SERVER_TITLE,
            description=SERVER_DESCRIPTION,
            version=APP_VERSION,
            instructions=INSTRUCTIONS,
            lifespan=lifespan,
        )
    )

    def register(name: str, fn: Callable[..., Any]) -> None:
        spec = tool_spec(name)
        if spec is None:  # pragma: no cover - guards spec/handler drift
            raise KeyError(f"missing tool spec for {name}")
        app.tool(
            **callable_kwargs(
                app.tool,
                name=spec.name,
                title=spec.title,
                description=spec.description,
                annotations=_annotations_for(spec),
            )
        )(fn)

    async def mkp_status(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_status", impl_status)

    async def mkp_version(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_version", impl_version)

    async def mkp_sn(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_sn", impl_sn)

    async def mkp_list_ports(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_list_ports", lambda _state: impl_list_ports())

    async def mkp_fs_list(ctx: Context, path: str, max_depth: int = -1, max_nodes: int = DEFAULT_MAX_NODES) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_fs_list", functools.partial(impl_fs_list, path=path, max_depth=max_depth, max_nodes=max_nodes))

    async def mkp_macro_list(ctx: Context, limits: int = 10, name: str = "") -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_macro_list", functools.partial(impl_macro_list, limits=limits, name=name))

    async def mkp_record_start(
        ctx: Context,
        log_name: str,
        width: int = 0,
        height: int = 0,
        start_x: int = -1,
        start_y: int = -1,
    ) -> dict[str, Any]:
        return await _run_tool(
            ctx,
            "mkp_record_start",
            functools.partial(
                impl_record_start,
                log_name=log_name,
                width=width,
                height=height,
                start_x=start_x,
                start_y=start_y,
            ),
        )

    async def mkp_record_stop(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_record_stop", impl_record_stop)

    async def mkp_cancel(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_cancel", impl_cancel)

    async def mkp_replay_status(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_replay_status", impl_replay_status)

    async def mkp_replay_start(ctx: Context, record_id: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_replay_start", functools.partial(impl_replay_start, record_id=record_id))

    async def mkp_replay_wait(
        ctx: Context,
        timeout_ms: int = REPLAY_WAIT_DEFAULT_TIMEOUT_MS,
        poll_ms: int = REPLAY_WAIT_DEFAULT_POLL_MS,
    ) -> dict[str, Any]:
        """Wait out the replay window on the event loop instead of a worker thread.

        Device state is read on a worker, the loop only sleeps. Progress is
        reported before every sleep, including the first, so a client that asked
        for notifications sees movement rather than one silent block.
        """
        state = ctx.request_context.lifespan_context
        try:
            budget_ms, interval_ms = replay_wait_clamp(timeout_ms, poll_ms)
            loop_started = anyio.current_time()
            timed_out = False
            while True:
                active, remaining_ms = await anyio.to_thread.run_sync(functools.partial(replay_window_remaining, state))
                waited_ms = int((anyio.current_time() - loop_started) * 1000)
                if not active:
                    break
                if budget_ms <= 0 or waited_ms >= budget_ms:
                    timed_out = True
                    break
                await _report_progress(
                    ctx,
                    progress=float(min(waited_ms, budget_ms)),
                    total=float(budget_ms),
                    message=f"replay still holds the device for about {max(remaining_ms // 1000, 1)}s",
                )
                await anyio.sleep(min(interval_ms, max(remaining_ms, 1)) / 1000.0)
            return await anyio.to_thread.run_sync(
                functools.partial(
                    impl_replay_wait,
                    state,
                    waited_ms=waited_ms,
                    timed_out=timed_out,
                    timeout_ms=budget_ms,
                    poll_ms=interval_ms,
                )
            )
        except Exception as exc:  # noqa: BLE001 - same in-envelope policy as _run_tool
            return await _failure(ctx, "mkp_replay_wait", exc)

    async def mkp_fs_delete(ctx: Context, path: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_fs_delete", functools.partial(impl_fs_delete, path=path))

    async def mkp_fs_clean(ctx: Context, path: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_fs_clean", functools.partial(impl_fs_clean, path=path))

    async def mkp_mouse(
        ctx: Context,
        action: str,
        x: int = 0,
        y: int = 0,
        wheel: int = 0,
        button: int = 1,
    ) -> dict[str, Any]:
        return await _run_tool(
            ctx,
            "mkp_mouse",
            functools.partial(impl_mouse, action=action, x=x, y=y, wheel=wheel, button=button),
        )

    async def mkp_key(ctx: Context, action: str, key: str = "", keys: str = "") -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_key", functools.partial(impl_key, action=action, key=key, keys=keys))

    async def mkp_record_delete(ctx: Context, record_id: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_record_delete", functools.partial(impl_record_delete, record_id=record_id))

    async def mkp_file_get(ctx: Context, path: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_file_get", functools.partial(impl_file_get, path=path))

    async def mkp_file_put(ctx: Context, path: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_file_put", functools.partial(impl_file_put, path=path))

    async def mkp_log_dump(
        ctx: Context,
        log_path: str,
        output_path: str,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        return await _run_tool(
            ctx,
            "mkp_log_dump",
            functools.partial(impl_log_dump, log_path=log_path, output_path=output_path, overwrite=overwrite),
        )

    async def mkp_json_to_log(ctx: Context, json_path: str, output_log_path: str) -> dict[str, Any]:
        return await _run_tool(
            ctx,
            "mkp_json_to_log",
            functools.partial(impl_json_to_log, json_path=json_path, output_log_path=output_log_path),
        )

    async def mkp_wifi_join(ctx: Context, ssid: str = "", password: str = "") -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_wifi_join", functools.partial(impl_wifi_join, ssid=ssid, password=password))

    async def mkp_wifi_auto(ctx: Context, state: str = "") -> dict[str, Any]:
        # The handler parameter is called auto_state so it cannot collide with the
        # APIState positional the wrapper has to forward, which is called state.
        return await _run_tool(ctx, "mkp_wifi_auto", functools.partial(impl_wifi_auto, auto_state=state))

    async def mkp_http_base(ctx: Context, url: str = "") -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_http_base", functools.partial(impl_http_base, url=url))

    async def mkp_alive(ctx: Context) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_alive", impl_alive)

    async def mkp_log_info(ctx: Context, path: str) -> dict[str, Any]:
        return await _run_tool(ctx, "mkp_log_info", functools.partial(impl_log_info, path=path))

    register("mkp_status", mkp_status)
    register("mkp_version", mkp_version)
    register("mkp_sn", mkp_sn)
    register("mkp_list_ports", mkp_list_ports)
    register("mkp_fs_list", mkp_fs_list)
    register("mkp_macro_list", mkp_macro_list)
    register("mkp_record_start", mkp_record_start)
    register("mkp_record_stop", mkp_record_stop)
    register("mkp_cancel", mkp_cancel)
    register("mkp_replay_status", mkp_replay_status)
    register("mkp_replay_start", mkp_replay_start)
    register("mkp_replay_wait", mkp_replay_wait)
    register("mkp_fs_delete", mkp_fs_delete)
    register("mkp_fs_clean", mkp_fs_clean)
    register("mkp_mouse", mkp_mouse)
    register("mkp_key", mkp_key)
    register("mkp_record_delete", mkp_record_delete)
    register("mkp_file_get", mkp_file_get)
    register("mkp_file_put", mkp_file_put)
    register("mkp_log_dump", mkp_log_dump)
    register("mkp_json_to_log", mkp_json_to_log)
    register("mkp_wifi_join", mkp_wifi_join)
    register("mkp_wifi_auto", mkp_wifi_auto)
    register("mkp_http_base", mkp_http_base)
    register("mkp_alive", mkp_alive)
    register("mkp_log_info", mkp_log_info)

    for resource_spec in RESOURCE_SPECS:
        _register_resource(app, resource_spec)

    return app


def _register_resource(app: MCPServer, resource_spec) -> None:
    if resource_spec.uri == "mkp://tools":
        async def read_tools() -> str:
            return json.dumps(spec_as_dict(), indent=2, ensure_ascii=False)

        implementation = read_tools
    elif resource_spec.uri == "mkp://directives":
        async def read_directives() -> str:
            return _directives_doc()

        implementation = read_directives
    else:  # pragma: no cover - guards spec drift
        raise KeyError(f"unhandled resource {resource_spec.uri}")

    app.resource(
        **callable_kwargs(
            app.resource,
            uri=resource_spec.uri,
            name=resource_spec.name,
            description=resource_spec.description,
        )
    )(implementation)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="mkp-mcp",
        description=(
            "MCP server exposing MKP device tools for AI agents. Phases: P0 read-only, "
            "P1 asynchronous recording, P2 replay, cleanup and input injection, P3 the "
            "record store, P4 file transfer, log conversion and link controls."
        ),

    )
    parser.add_argument(
        "--transport",
        default="stdio",
        choices=["stdio"],
        help="Only stdio is implemented; streamable-http is deferred, see docs/mcp-server-spec.md.",
    )
    parser.add_argument("--log-level", default="INFO", help="Python log level; logs always go to stderr.")
    parser.add_argument("--print-spec", action="store_true", help="Print the JSON tool contract and exit.")
    args = parser.parse_args(argv)

    if args.print_spec:
        print(json.dumps(spec_as_dict(), indent=2, ensure_ascii=False))
        return

    logging.basicConfig(stream=sys.stderr, level=getattr(logging, str(args.log_level).upper(), logging.INFO))
    logger.info("mkp-mcp starting transport=%s mcp_sdk_major=%s", args.transport, SDK_MAJOR)
    create_mcp_server().run("stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
