"""JSON shapes returned by the server (contracts.md §1, §4, §10.3).

They are plain dicts at run time; the TypedDicts only help editors and mypy.
Every key is optional because the server omits what the OS did not give.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple, TypedDict, Union


class Bounds(TypedDict):
    x: int
    y: int
    w: int
    h: int


# "class" is a keyword, hence the functional form.
Node = TypedDict(
    "Node",
    {
        "role": str,
        "native_role": str,
        "source": str,
        "confidence": float,
        "name": str,
        "description": str,
        "value": str,
        "native_id": str,
        "class": str,
        "app": str,
        "pid": int,
        "bounds": Bounds,
        "window_bounds": Bounds,
        "states": List[str],
        "actions": List[str],
        "sources": List[str],
        "child_count": int,
        "children": List["Node"],
    },
    total=False,
)


class ActionResult(TypedDict, total=False):
    ok: bool
    action: str
    via: str
    target: Node


class SelectorReport(TypedDict, total=False):
    selector: str
    unique: bool
    alternatives: List[str]


class Health(TypedDict, total=False):
    name: str
    version: str
    protocol: int
    pid: int
    fixture: bool


#: A screen point: ``(x, y)`` or ``{"x": …, "y": …}``.
Point = Union[Tuple[int, int], Dict[str, int]]

JSON = Dict[str, Any]
