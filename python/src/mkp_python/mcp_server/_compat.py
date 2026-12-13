"""Compatibility layer over the MCP Python SDK.

``mcp`` 2.x renamed ``FastMCP`` to ``MCPServer`` and moved ``ToolAnnotations``
between camelCase (``mcp.types``) and snake_case (``mcp_types``) field naming.
Both majors expose the tool-registration API we need with the same signature, so
P0 keeps one code path and lets the pinned extra move between majors.
"""

from __future__ import annotations

import inspect
from typing import Any, Callable

try:  # mcp >= 2: FastMCP was renamed to MCPServer
    from mcp.server.mcpserver import Context, MCPServer

    SDK_MAJOR = 2
except ModuleNotFoundError:  # mcp 1.x; importing mcp.server.fastmcp raises on 2.x
    from mcp.server.fastmcp import Context
    from mcp.server.fastmcp import FastMCP as MCPServer

    SDK_MAJOR = 1

try:
    from mcp.types import ToolAnnotations
except ModuleNotFoundError:  # pragma: no cover - depends on SDK minor
    from mcp_types import ToolAnnotations  # type: ignore[no-redef]

_ANNOTATION_FIELDS = set(getattr(ToolAnnotations, "model_fields", {}))


def callable_kwargs(target: Callable[..., Any], **kwargs: Any) -> dict[str, Any]:
    """Keep only the kwargs ``target`` accepts, so one call site serves both SDK majors."""
    try:
        accepted = set(inspect.signature(target).parameters)
    except (TypeError, ValueError):  # pragma: no cover - builtins/Callable edge cases
        return kwargs
    return {key: value for key, value in kwargs.items() if key in accepted}


def tool_annotations(
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
    open_world: bool = False,
) -> Any:
    """Build ``ToolAnnotations`` regardless of the SDK's field naming convention."""
    if "readOnlyHint" in _ANNOTATION_FIELDS:
        return ToolAnnotations(
            readOnlyHint=read_only,
            destructiveHint=destructive,
            idempotentHint=idempotent,
            openWorldHint=open_world,
        )
    return ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=destructive,
        idempotent_hint=idempotent,
        open_world_hint=open_world,
    )
