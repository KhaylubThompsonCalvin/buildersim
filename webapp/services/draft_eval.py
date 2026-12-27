"""How accurate is AI drafting? A fixed set of fictional manager messages, scored (accuracy rule, 2026-10-18).

A draft is "right" only when every line matches and nothing needless was asked. A miss the app would stop
on (an open question or size check) is "asked"; a miss it would let through is "silent", the one that
costs money, so the report counts it apart. Pure functions; the paid run is `flask ai-eval`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CASES_PATH = Path(__file__).resolve().parents[2] / "data" / "draft_eval" / "turn_requests.json"
_WORDS = ("unit", "pack", "size", "package")


@dataclass
class Result:
    id: str
    verdict: str                    # right | asked | silent
    notes: list[str] = field(default_factory=list)


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def ideal_answer(case: dict) -> dict:
    """The raw drafter answer a perfect model would give for this case."""
    items = []
    for e in case["expect"]:
        raw = {"unit": e["unit"], "pack": f"turnover.{e['pack']}", "choices": {}, "evidence": "",
               "counts": {k: v for k, v in e.items() if k not in _WORDS}}
        if e["pack"] in ("apartment_paint", "cleaning"):
            raw["counts"]["units"] = 1
        if e.get("package") and e["package"] != "?":
            raw["choices"]["package"] = e["package"]
        size = e.get("size", "?")
        if size == "studio":
            raw["beds"] = 0
        elif size != "?":
            raw["beds"], raw["baths"] = (int(n) for n in size.split("x"))
        items.append(raw)
    return {"items": items, "questions": ["(a question)"] if case.get("ask") else []}


def _facts(unit, pack, size, package, counts) -> set[tuple]:
    """One line as comparable facts. Counts carry no pack: a heavy clean bills the same from either pack."""
    facts = {(unit, k, int(v)) for k, v in counts.items() if v}
    if size is not None:
        facts.add((unit, pack, "size", size))
    if package not in (None, "?"):
        facts.add((unit, pack, "package", package))
    return facts


def score(case: dict, draft) -> Result:
    want: set[tuple] = set()
    any_package = {(e["unit"].lower(), e["pack"]) for e in case["expect"] if e.get("package") == "?"}
    for e in case["expect"]:
        counts = {k: v for k, v in e.items() if k not in _WORDS}
        if e["pack"] in ("apartment_paint", "cleaning"):
            counts[f"units:{e['pack']}"] = 1
        want |= _facts(e["unit"].lower(), e["pack"], e.get("size"), e.get("package"), counts)
    got: list[tuple] = []
    for i in draft.items:
        unit, pack = i.unit.lower(), i.assembly_id.removeprefix("turnover.")
        counts = {(f"units:{pack}" if k == "units" else k): v for k, v in i.inputs.items() if not isinstance(v, str)}
        size = ("?" if i.size_check else i.inputs.get("unit_type")) if i.sizes else None
        package = None if (unit, pack) in any_package else i.inputs.get("package")
        got += sorted(_facts(unit, pack, size, package, counts), key=str)
    notes = [f"missing {' '.join(map(str, f))}" for f in sorted(want - set(got), key=str)]
    notes += [f"extra {' '.join(map(str, f))}" for f in sorted(set(got) - want, key=str)]
    if len(got) != len(set(got)):
        notes.append("the same work drafted twice")
    asked = bool(draft.questions or draft.dropped)
    if asked and not case.get("ask"):
        notes.append("asked or left something out when the message was clear")
    if case.get("ask") and not asked:
        notes.append("should have asked")
    if not notes:
        return Result(case["id"], "right")
    stops = asked or any(i.size_check for i in draft.items)
    return Result(case["id"], "asked" if stops else "silent", notes)
