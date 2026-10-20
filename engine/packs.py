"""Load and validate YAML assembly packs.

Every formula is compiled at load time, so a malformed pack fails at startup
rather than mid-bid.
"""
from __future__ import annotations

import hashlib
import pathlib
import re

import yaml

from engine.expr import ExpressionError, compile_expr
from engine.models.assembly import Assembly


class PackError(ValueError):
    """Raised when a pack is structurally or semantically invalid."""


def load_pack(path: pathlib.Path) -> Assembly:
    raw_bytes = path.read_bytes()
    pack_hash = hashlib.sha256(raw_bytes).hexdigest()
    try:
        data = yaml.safe_load(raw_bytes.decode("utf-8"))
    except yaml.YAMLError as exc:
        raise PackError(f"{path.name}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PackError(f"{path.name}: pack must be a mapping")

    try:
        assembly = Assembly(**data, pack_hash=pack_hash)
    except Exception as exc:  # pydantic ValidationError
        raise PackError(f"{path.name}: {exc}") from exc

    _validate(assembly, path.name)
    return assembly


def _validate(assembly: Assembly, label: str) -> None:
    if not assembly.steps:
        raise PackError(f"{label}: assembly must declare at least one step")
    if not assembly.materials and not assembly.labor:
        raise PackError(f"{label}: assembly must declare materials or labor")

    declared = {src.id for src in assembly.sources}
    if assembly.sources:                                  # never invent a number: every quantity cites its source
        for spec in assembly.materials:
            if not spec.source:
                raise PackError(f"{label}: material {spec.sku} must cite a source (the pack declares sources)")
            if spec.source not in declared:
                raise PackError(f"{label}: material {spec.sku} cites unknown source {spec.source!r}")

    texts = {i.key for i in assembly.inputs if i.type == "choice" and any(isinstance(c, str) for c in (i.choices or []))}
    keys = assembly.input_keys - texts                   # text choices may fill material codes, never formulas
    used: set[str] = set()
    for spec in assembly.materials:
        for name in re.findall(r"\{(\w+)\}", spec.sku):
            if name not in texts:
                raise PackError(f"{label}: material {spec.sku}: placeholder {{{name}}} must be a text choice input")
            used.add(name)
        for name in texts:
            if re.search(rf"{name}", spec.qty):
                raise PackError(f"{label}: material {spec.sku}: text input {name!r} cannot be used in a formula")
        used |= _compile(spec.qty, keys, label, f"material {spec.sku}").names
    for spec in assembly.labor:
        used |= _compile(spec.quantity, keys, label, f"labor {spec.trade}").names

    unused = keys - used
    if unused:
        raise PackError(f"{label}: inputs {sorted(unused)} declared but never used")

    for spec in assembly.inputs:
        if spec.type == "choice" and not spec.choices:
            raise PackError(f"{label}: input {spec.key!r} is type choice but has no choices")


def _compile(src: str, keys: set[str], label: str, where: str):
    try:
        return compile_expr(src, keys)
    except ExpressionError as exc:
        raise PackError(f"{label}: {where}: {exc}") from exc


def load_all(directory: pathlib.Path) -> dict[str, Assembly]:
    packs: dict[str, Assembly] = {}
    for path in sorted(directory.rglob("*.yaml")):
        assembly = load_pack(path)
        if assembly.id in packs:
            raise PackError(f"duplicate assembly id {assembly.id!r} at {path}")
        packs[assembly.id] = assembly
    return packs
