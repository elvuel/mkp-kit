from .spec import (
    ANNOTATION_KINDS,
    DESTRUCTIVE,
    INSTRUCTIONS,
    MUTATE,
    READ_ONLY,
    RESOURCE_SPECS,
    SERVER_DESCRIPTION,
    SERVER_NAME,
    SERVER_TITLE,
    TOOL_SPECS,
    ToolParamSpec,
    ToolSpec,
    spec_as_dict,
    tool_spec,
)

__all__ = [
    "ANNOTATION_KINDS",
    "DESTRUCTIVE",
    "INSTRUCTIONS",
    "MUTATE",
    "RESOURCE_SPECS",
    "SERVER_DESCRIPTION",
    "SERVER_NAME",
    "SERVER_TITLE",
    "READ_ONLY",
    "TOOL_SPECS",
    "ToolParamSpec",
    "ToolSpec",
    "create_mcp_server",
    "spec_as_dict",
    "tool_spec",
]


def __getattr__(name: str):
    # Lazy so importing mkp_python.mcp_server for the pure contract does not
    # require the optional ``mcp`` extra.
    if name == "create_mcp_server":
        from .server import create_mcp_server

        return create_mcp_server
    raise AttributeError(name)
