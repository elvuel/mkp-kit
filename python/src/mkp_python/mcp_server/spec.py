"""Machine-readable contract for the MKP MCP tool surface.

This module is pure data: it must not import ``mcp``, ``fastapi`` or ``serial``.
It is the single source of truth for tool names, titles, descriptions and
annotations. ``server.py`` registers tools from these specs, ``mkp://tools``
serves them to clients, and ``docs/mcp-server-spec.md`` mirrors them as the
contract of the surface. The surface is Python-only by decision; that document is
a port guide should one ever be wanted, not an open porting task.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SERVER_NAME = "mkp"
SERVER_TITLE = "MKP Device Control"
SERVER_DESCRIPTION = (
    "Control an MKP macro-keyboard device: query device state, browse and clean the device "
    "filesystem, record and replay macros, and inject mouse or keyboard input into the host "
    "the device is plugged into."
)

# Emitted verbatim as MCP ``instructions``: global rules an agent needs before
# calling any tool. Keep in sync with docs/mcp-server-spec.md.
INSTRUCTIONS = """\
MKP device contract:
- Device paths are absolute under /eMMC/applog. A relative path is expanded with
  the same rule the SDK uses, and .log suffixes are added by the SDK, not by you.
- Synchronous directives block up to MKP_SYNC_DIRECTIVE_TIMEOUT_MS (default 10000ms).
- alog/astop/aplay/acancel are asynchronous: they return before the device is done.
  A recording keeps running until you call mkp_record_stop; nothing stops it for you.
- Exactly one recording may run. While one is running mkp_record_start fails with
  error_type StateConflictError; recordings are never queued.
- mkp_cancel sends acancel and clears the replay window, but it does NOT release a
  recording: after cancelling during a recording you still owe a mkp_record_stop.
- A running replay blocks other directives until release_after. If a response carries
  retry_after_seconds, wait that long instead of retrying in a loop.
- mkp_fs_delete / mkp_fs_clean are irreversible. A blank path is rejected, but an explicit
   absolute path is honoured, so confirm the exact path with mkp_fs_list first.
- mkp_record_delete is the record-store twin of mkp_fs_delete and the only tool that makes a
  recording stop being listed: the device file goes first, the row only after it succeeds.
- After mkp_replay_start every other directive blocks until release_after. Wait with
  mkp_replay_wait, which sends progress notifications, instead of polling mkp_replay_status.
- m10 x/y/wheel are RELATIVE deltas, not absolute coordinates, and mkp_mouse / mkp_key type
  or click into the host the device is plugged into. Keep hands off the mouse and keyboard.
- mkp_key tracks held keys inside this server process: pair down/up through the same server
  and use action=release_all to drop a stuck modifier.
- File transfer moves paths, never bytes: mkp_file_get pulls a file from the file server
  into the device, mkp_file_put pushes a device file out, and both need a reachable
  mkp-file-server plus the base URL from mkp_http_base. mkp_log_dump writes the
  converted JSON to a host path and answers counts instead of events.
- Transfers, conversions and Wi-Fi association wait up to 30s rather than the 10s sync
  default; raise MKP_SYNC_DIRECTIVE_TIMEOUT_MS above 30000 for a large file.
- mkp_wifi_auto, mkp_http_base and mkp_wifi_join answer the current value when you send
  no argument, and mode in the reply says which of the two happened.
- mkp_wifi_join takes a Wi-Fi password exactly once and never echoes it: it is absent
  from the envelope, notes, hint and server log, so ask for the ssid when something fails.
- Every tool returns the same envelope the HTTP API returns: {"ok": bool, ...}.
  On failure it is {"ok": false, "error": str, "error_type": str, "notes": [str]}
  where notes carry the serial debug-capture path written by the SDK, and a conflict may
  add retry_after_seconds plus the replay timestamps. No tool ever fails at the protocol
  level, so always read "ok" before using any other key.\
"""

# --------------------------------------------------------------------------
# Annotation kinds (mapped to ToolAnnotations by server._annotations_for)
# --------------------------------------------------------------------------
# read_only:  no device or record-store mutation, safe to retry.
# mutate:     changes device or record-store state, retry is not automatically safe.
# destructive: can discard in-flight device work, so a client should confirm first.
READ_ONLY = "read_only"
MUTATE = "mutate"
DESTRUCTIVE = "destructive"
ANNOTATION_KINDS = (READ_ONLY, MUTATE, DESTRUCTIVE)


@dataclass(frozen=True, slots=True)
class ToolParamSpec:
    name: str
    type: str
    description: str
    required: bool = False
    default: str = ""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    title: str
    directive: str
    annotation: str
    description: str
    # open_world_hint: true when the tool performs I/O against the device.
    open_world: bool = False
    params: tuple[ToolParamSpec, ...] = ()
    returns: str = ""
    phase: str = "P0"


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="mkp_status",
        title="Device status",
        directive="status",
        annotation=READ_ONLY,
        description=(
            "Serial link, recording and replay state in one cheap call. Call this first. "
            "Mirrors GET /health: ready=false means the device is not usable right now."
        ),
        returns="ok, status(up|degraded), ready, db_ready, serial, alog, replay",
    ),
    ToolSpec(
        name="mkp_version",
        title="Firmware version",
        directive="aversion",
        annotation=READ_ONLY,
        open_world=True,
        description=(
            "Read the device firmware version. mkp_device.uver is the MCU version and "
            "mkp_device.aver is the algorithm version. Requires an open serial port."
        ),
        returns="ok, directive, mkp_server, mkp_device{uver,aver}",
    ),
    ToolSpec(
        name="mkp_sn",
        title="Device serial number",
        directive="sn",
        annotation=READ_ONLY,
        open_world=True,
        description=(
            "Read the device serial number. Use this to prove which physical unit you are "
            "talking to before doing anything destructive in later phases."
        ),
        returns="ok, directive, sn",
    ),
    ToolSpec(
        name="mkp_list_ports",
        title="List serial ports",
        directive="",
        annotation=READ_ONLY,
        description=(
            "Enumerate serial ports visible to this host and flag the ones matching the MKP USB "
            "serial chip (compare vid/pid against mkp_usb_vid/mkp_usb_pid in the response). Needs "
            "no open port, so it still works when mkp_status is degraded. Set MKP_SF_PORT to the "
            "chosen device to pin the session."
        ),
        returns="ok, directive, count, ports[{device,description,vid,pid,is_mkp}], mkp_usb_vid, mkp_usb_pid",
    ),
    ToolSpec(
        name="mkp_fs_list",
        title="List device directory",
        directive="list_dir",
        annotation=READ_ONLY,
        open_world=True,
        description=(
            "List one directory on the device filesystem (usually /eMMC/applog). Output is "
            "bounded: max_depth<=0 means unlimited, and truncated=true tells you nodes were "
            "dropped, so narrow the path instead of assuming you saw everything."
        ),
        params=(
            ToolParamSpec("path", "string", "Device path; relative paths expand under /eMMC/applog.", required=True),
            ToolParamSpec("max_depth", "integer", "0 or negative means unlimited.", default="-1"),
            ToolParamSpec("max_nodes", "integer", "Hard cap on returned nodes to protect your context window.", default="400"),
        ),
        returns="ok, directive, path, rootDir, count, truncated, max_depth, max_nodes",
    ),
    ToolSpec(
        name="mkp_macro_list",
        title="List recorded macros",
        directive="list",
        annotation=READ_ONLY,
        description=(
            "List macros persisted by the server when a recording stopped. limits is clamped "
            "to 1..10 exactly like GET /api/v1/directives/list; use name for a substring filter. "
            "The returned unique_id is what a later replay phase consumes."
        ),
        params=(
            ToolParamSpec("limits", "integer", "Clamped to 1..10.", default="10"),
            ToolParamSpec("name", "string", "Optional substring filter on the macro name.", default=""),
        ),
        returns="ok, directive, limits, count, records[], name?",
    ),
    # --- P1: asynchronous recording -------------------------------------------------
    ToolSpec(
        name="mkp_record_start",
        title="Start recording",
        directive="alog",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Start an asynchronous macro recording and return immediately: the device keeps "
            "recording until mkp_record_stop, and nothing times it out for you. Exactly one "
            "recording may run, so error_type=StateConflictError means an earlier stop is still "
            "owed. start_x/start_y of -1 means unset and sends 0, and 0 width/height fall back "
            "to the host screen size, so calling this with only log_name records the whole screen."
        ),
        params=(
            ToolParamSpec(
                "log_name",
                "string",
                "Label stored with the recording. It is not trimmed, matching POST "
                "/api/v1/directives/alog, so a whitespace-only name is accepted here too.",
                required=True,
            ),
            ToolParamSpec("width", "integer", "Recording area width; 0 uses the host screen width.", default="0"),
            ToolParamSpec("height", "integer", "Recording area height; 0 uses the host screen height.", default="0"),
            ToolParamSpec("start_x", "integer", "Cursor X captured with the recording; -1 means unset and sends 0.", default="-1"),
            ToolParamSpec("start_y", "integer", "Cursor Y captured with the recording; -1 means unset and sends 0.", default="-1"),
        ),
        returns="ok, directive, id, log_name, status(started)",
        phase="P1",
    ),
    ToolSpec(
        name="mkp_record_stop",
        title="Stop recording",
        directive="astop",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Stop the recording started by mkp_record_start and persist what the device "
            "captured. The device-side stop happens first, so when persisted=false read "
            "persist_error before retrying: the take is already lost. With no recording running "
            "it still succeeds and writes nothing, which is why status distinguishes the two."
        ),
        returns="ok, directive, id?, status, persisted?, macro_record_id?, persist_error?",
        phase="P1",
    ),
    ToolSpec(
        name="mkp_cancel",
        title="Cancel device operation",
        directive="acancel",
        annotation=DESTRUCTIVE,
        open_world=True,
        description=(
            "Send acancel to abort the device-side operation and clear the server replay window. "
            "It is the only way to release a replay started elsewhere. Marked destructive: work "
            "in flight is discarded and cannot be recovered, and a recording is NOT released by "
            "it, so a subsequent mkp_record_stop is still required."
        ),
        returns="ok, directive, id, was_running, status(cancel_sent)",
        phase="P1",
    ),
    ToolSpec(
        name="mkp_replay_status",
        title="Replay window state",
        directive="replay_status",
        annotation=READ_ONLY,
        open_world=False,
        description=(
            "Report the replay window without sending a directive: running, current_id, "
            "started_at, estimated_done_at, release_after and active. While active is true other "
            "directives are blocked; retry_after_seconds says how long to wait instead of polling."
        ),
        returns="ok, directive, replay{running,current_id,started_at,estimated_done_at,release_after,active,retry_after_seconds?}",
        phase="P1",
    ),
    ToolSpec(
        name="mkp_replay_start",
        title="Replay a recording",
        directive="aplay",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Replay one recorded macro on the device. record_id is the unique_id from "
            "mkp_macro_list. Returns as soon as the device accepts the replay: the window it "
            "opens blocks every other directive until release_after, so read estimated_done_at "
            "rather than guessing, and use mkp_replay_wait instead of polling. The host cursor "
            "is warped to the recording start point first, so replaying moves the pointer. A "
            "replay already in flight answers with the conflict envelope plus "
            "retry_after_seconds."
        ),
        returns="ok, directive, id, mkp_path, status(started), estimated_done_at, release_after",
        params=(
            ToolParamSpec(
                "record_id",
                "string",
                "unique_id of the recorded macro to replay, exactly as mkp_macro_list reported it.",
                required=True,
            ),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_replay_wait",
        title="Wait for a replay to finish",
        directive="replay_wait",
        annotation=READ_ONLY,
        open_world=False,
        description=(
            "Block until the replay window opened by mkp_replay_start closes, sending MCP "
            "progress notifications while it waits. This is the polite alternative to polling "
            "mkp_replay_status in a loop, and it returns immediately when nothing is blocking. "
            "timeout_ms is clamped to 120000 and a timed_out result is still ok=true: the "
            "window can simply outlast the wait, and replay.retry_after_seconds says how much "
            "longer to allow."
        ),
        returns="ok, directive, completed, timed_out, waited_ms, timeout_ms, poll_ms, replay{...}",
        params=(
            ToolParamSpec(
                "timeout_ms",
                "integer",
                "Longest time to block; 0 reports the current window without waiting.",
                default="15000",
            ),
            ToolParamSpec(
                "poll_ms",
                "integer",
                "Delay between window checks; progress notifications follow this cadence.",
                default="250",
            ),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_fs_delete",
        title="Delete a device file",
        directive="delete_file",
        annotation=DESTRUCTIVE,
        open_world=True,
        description=(
            "Delete one file under /eMMC/applog on the device. The SDK appends the .log suffix "
            "when the path has none and refuses anything outside the working directory. A blank "
            "path is rejected instead of defaulting to the root, because the default here would "
            "be a device-wide wipe. Nothing is recoverable, so confirm the exact path with "
            "mkp_fs_list first. path echoes what was actually sent."
        ),
        returns="ok, directive, path, status(deleted)",
        params=(
            ToolParamSpec(
                "path",
                "string",
                "Device file to delete; a relative path expands under /eMMC/applog and gains .log.",
                required=True,
            ),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_fs_clean",
        title="Clean a device directory",
        directive="clean_dir",
        annotation=DESTRUCTIVE,
        open_world=True,
        description=(
            "Clean a directory tree under /eMMC/applog on the device. A blank path is rejected "
            "rather than defaulting to the root, but an explicit absolute root is honoured and "
            "does wipe the whole working directory, so pass a leaf path. The device reports no "
            "structured output, so verify the result with mkp_fs_list instead of assuming."
        ),
        returns="ok, directive, path, status(cleaned)",
        params=(
            ToolParamSpec(
                "path",
                "string",
                "Device directory to clean; a relative path expands under /eMMC/applog.",
                required=True,
            ),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_mouse",
        title="Inject mouse input",
        directive="m10",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Send one mouse action from the device to the host it is plugged into. x, y and "
            "wheel are RELATIVE deltas, not absolute coordinates, so the host cursor moves from "
            "wherever it happens to be. action selects the knobs used: move sends x/y, wheel "
            "sends wheel, button sends a mask (1 left, 2 right, 3 both, 4 middle, 8 back, 16 "
            "forward) and release drops every button. m10 has no structured output, so ok=true "
            "means the device acknowledged the directive, not that the host reacted the way you "
            "hoped."
        ),
        returns="ok, directive, action, x?, y?, wheel?, button?, status(sent)",
        params=(
            ToolParamSpec(
                "action",
                "string",
                "One of move, wheel, button, release.",
                required=True,
            ),
            ToolParamSpec("x", "integer", "Relative X delta for move; negative moves left.", default="0"),
            ToolParamSpec("y", "integer", "Relative Y delta for move; negative moves up.", default="0"),
            ToolParamSpec("wheel", "integer", "Wheel ticks for wheel; positive scrolls up, negative down.", default="0"),
            ToolParamSpec("button", "integer", "Button mask for button: 1, 2, 3, 4, 8 or 16.", default="1"),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_key",
        title="Inject keyboard input",
        directive="kpad",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Send one keyboard action from the device to the host it is plugged into. tap presses "
            "and releases: keys is a whitespace-separated combination such as MOD_LCTRL S and "
            "wins over key. down and up hold or release a key, and release_all drops every held "
            "key. Held-key bookkeeping lives in this server process, so pair down and up through "
            "the same server and use release_all to recover from a stuck modifier. An unknown key "
            "name fails naming the key."
        ),
        returns="ok, directive, action, keys?, status(sent)",
        params=(
            ToolParamSpec(
                "action",
                "string",
                "One of tap, down, up, release_all.",
                required=True,
            ),
            ToolParamSpec(
                "key",
                "string",
                "Single key name for down / up / tap, such as A, ENTER, TAB or MOD_LCTRL.",
                default="",
            ),
            ToolParamSpec(
                "keys",
                "string",
                "Whitespace-separated key names for tap, for example MOD_LCTRL S; overrides key.",
                default="",
            ),
        ),
        phase="P2",
    ),
    ToolSpec(
        name="mkp_record_delete",
        title="Delete a stored recording",
        directive="record_delete",
        annotation=DESTRUCTIVE,
        open_world=True,
        description=(
            "Drop one row from the record store, addressed by the unique_id that mkp_macro_list "
            "returned. When the row still names a device file, that file is deleted FIRST and the "
            "row only follows a successful device call, so a closed port leaves the recording "
            "listed instead of orphaning a file. mkp_fs_delete is the opposite tool: it removes a "
            "file and leaves the row, so only this one makes a recording stop being listed. A "
            "recording that is replaying right now is refused with retry_after_seconds. Confirm "
            "the id with mkp_macro_list first; nothing here is recoverable."
        ),
        returns="ok, directive, id, file_deleted(present only when the row named a device file)",
        params=(
            ToolParamSpec(
                "record_id",
                "string",
                "unique_id of the stored recording, exactly as returned by mkp_macro_list.",
                required=True,
            ),
        ),
        phase="P3",
    ),
    ToolSpec(
        name="mkp_file_get",
        title="Pull a file into the device",
        directive="aget",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Fetch one file from the running mkp-file-server into the device. path "
            "addresses the FILE SERVER (relative to its root) and is sent verbatim, not "
            "expanded under /eMMC/applog like mkp_fs_list does. Requires the base URL to "
            "point at a reachable file server - check it with mkp_http_base first. Bytes "
            "never come back through MCP: status is the device line, and verification is "
            "mkp_fs_list on the destination directory."
        ),
        returns="ok, directive, path, status",
        params=(
            ToolParamSpec(
                "path",
                "string",
                "Path on the file server to fetch. No whitespace, no device-path expansion.",
                required=True,
            ),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_file_put",
        title="Upload a device file",
        directive="aput",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Upload one file from the device to the file server. path addresses the DEVICE "
            "(for example /eMMC/applog/demo.log) and is sent verbatim; where it lands on "
            "the server is the file server root policy. The device only accepts a reply "
            "saying Upload OK, so a file the device cannot read arrives as a failure "
            "envelope naming the reason. Nothing travels back over MCP."
        ),
        returns="ok, directive, path, status",
        params=(
            ToolParamSpec(
                "path",
                "string",
                "Device-side file to upload, typically under /eMMC/applog.",
                required=True,
            ),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_log_dump",
        title="Convert a device log to action JSON",
        directive="adumj",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Convert one device log into action JSON and write it to a file on the machine "
            "running this server. The events are deliberately NOT in the answer: a dump of "
            "a long recording is megabytes and would consume your whole context window, so "
            "you get output_path, bytes, event_count and meta instead. output_path is a "
            "HOST path, parents are created, and it is not jailed to any directory. An "
            "existing host file is refused unless overwrite is true."
        ),
        returns="ok, directive, path, output_path, bytes, event_count, format, version, meta",
        params=(
            ToolParamSpec("log_path", "string", "Device-side log to convert, e.g. /eMMC/applog/demo.log.", required=True),
            ToolParamSpec("output_path", "string", "Host file to write the JSON to. Not a device path.", required=True),
            ToolParamSpec("overwrite", "boolean", "Replace output_path if it already exists.", default="false"),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_json_to_log",
        title="Convert action JSON to a device log",
        directive="ajson2log",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Convert an action JSON that already sits on the device back into MKP log "
            "format. Both paths address the DEVICE filesystem - this is the inverse of "
            "mkp_log_dump, but there is no host leg at all, so nothing is written on this "
            "machine. The directive has no structured reply: status is the device line, and "
            "verification that a playable log exists is mkp_log_info or mkp_fs_list."
        ),
        returns="ok, directive, json_path, output_log_path, status",
        params=(
            ToolParamSpec("json_path", "string", "Device-side action JSON to convert.", required=True),
            ToolParamSpec("output_log_path", "string", "Device-side log file to create.", required=True),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_wifi_join",
        title="Join a Wi-Fi network",
        directive="join",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Connect the device to a Wi-Fi network, or read the saved state when you send "
            "neither argument. ssid and password go together - a half credential is "
            "refused. Neither contains whitespace, because the directive line is "
            "space-separated. The password is never echoed: not in the envelope, the notes, "
            "the hint or the server log, and the reply is only ever connected or connecting. "
            "Expect up to 30s while the radio associates."
        ),
        returns="ok, directive, mode, ssid(present when joining), status(connected|connecting)",
        params=(
            ToolParamSpec("ssid", "string", "Network name. Omit together with password to query.", default=""),
            ToolParamSpec("password", "string", "Network passphrase. Sent once, never returned.", default=""),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_wifi_auto",
        title="Query or set Wi-Fi auto-connect",
        directive="wifi_auto",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Read or change whether the device reconnects by itself. An empty argument "
            "queries; 1 enables and 0 disables, and nothing else is accepted. The reply "
            "uses the device vocabulary, not yours: state is on or off, and an empty state "
            "means the device acknowledged without echoing the flag, so confirm with a "
            "query call. mode says whether this call set or read."
        ),
        returns="ok, directive, mode(query|set), state(on|off|empty)",
        params=(
            ToolParamSpec("state", "string", "1 to enable, 0 to disable, empty to query.", default=""),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_http_base",
        title="Query or set the file-service base URL",
        directive="ahttpbase",
        annotation=MUTATE,
        open_world=True,
        description=(
            "Read or change the base URL the device uses for file transfer. Setting it is "
            "the precondition for mkp_file_get, mkp_file_put and mkp_json_to_log: the URL "
            "has to be reachable FROM THE DEVICE, not from this host, so an address that "
            "works in a browser here can still be wrong there. An empty argument queries, "
            "and the reply always carries the value the device reports."
        ),
        returns="ok, directive, mode(query|set), ahttpbase",
        params=(
            ToolParamSpec("url", "string", "Base URL to set, for example http://192.168.1.20:8033. Empty queries.", default=""),
        ),
        phase="P4",
    ),
    ToolSpec(
        name="mkp_alive",
        title="Device heartbeat",
        directive="alive",
        annotation=READ_ONLY,
        open_world=True,
        description=(
            "Ask the firmware whether it is awake. mkp_status reports this server's own "
            "link state; alive is the cheaper proof that the firmware still answers with "
            "its own clock, which is the difference between a dead device and a stuck read "
            "loop on this host. The heartbeat keeps the model key timetamp - the misspelling "
            "is the wire key."
        ),
        returns="ok, directive, heartbeat{timetamp}",
        phase="P4",
    ),
    ToolSpec(
        name="mkp_log_info",
        title="Inspect a device log header",
        directive="ainsp",
        annotation=READ_ONLY,
        open_world=True,
        description=(
            "Read the header of one device log: duration in seconds and milliseconds, the "
            "screen size it was recorded on, and its start position. Cheaper than a replay "
            "and the right check before committing to one, because a log recorded at another "
            "resolution will replay somewhere else on the screen. path is sent verbatim and "
            "has no default."
        ),
        returns="ok, directive, path, log{seconds,milsec,width,heigh,stpos}",
        params=(
            ToolParamSpec("path", "string", "Device-side log to inspect, e.g. /eMMC/applog/demo.log.", required=True),
        ),
        phase="P4",
    ),
)


@dataclass(frozen=True, slots=True)
class ResourceSpec:
    uri: str
    name: str
    description: str
    always_available: bool = True


RESOURCE_SPECS: tuple[ResourceSpec, ...] = (
    ResourceSpec(
        uri="mkp://tools",
        name="MKP tool contract",
        description="JSON contract of every exposed tool; identical to --print-spec output.",
    ),
    ResourceSpec(
        uri="mkp://directives",
        name="MKP shared command reference",
        description=(
            "Repository directives.md. File-backed: set MKP_DOCS_DIR to the directory holding "
            "directives.md when running from an installed wheel."
        ),
        always_available=False,
    ),
)


def tool_spec(name: str) -> ToolSpec | None:
    for spec in TOOL_SPECS:
        if spec.name == name:
            return spec
    return None


def spec_as_dict() -> dict[str, object]:
    """JSON-serializable contract used by ``mkp://tools`` and ``--print-spec``."""
    return {
        "server": {
            "name": SERVER_NAME,
            "title": SERVER_TITLE,
            "description": SERVER_DESCRIPTION,
            "instructions": INSTRUCTIONS,
        },
        "tools": [
            {
                "name": spec.name,
                "title": spec.title,
                "directive": spec.directive,
                "annotation": spec.annotation,
                "open_world": spec.open_world,
                "description": spec.description,
                "phase": spec.phase,
                "returns": spec.returns,
                "params": [
                    {
                        "name": p.name,
                        "type": p.type,
                        "description": p.description,
                        "required": p.required,
                        "default": p.default,
                    }
                    for p in spec.params
                ],
            }
            for spec in TOOL_SPECS
        ],
        "resources": [
            {
                "uri": r.uri,
                "name": r.name,
                "description": r.description,
                "always_available": r.always_available,
            }
            for r in RESOURCE_SPECS
        ],
    }
