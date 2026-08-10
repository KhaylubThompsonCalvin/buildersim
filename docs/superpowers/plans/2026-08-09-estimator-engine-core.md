# BuilderSim Estimator Engine Core — Implementation Plan (Plan 1 of 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the pure-Python estimating engine and CLI that turns measurements into a fully traceable priced bid — materials, burdened labor, overhead, margin, price — with every number carrying its source, date, and confidence.

**Architecture:** A dependency-free domain engine (`engine/`) with no web framework and no ORM. Trade math lives in YAML assembly packs evaluated by a whitelist AST evaluator, never `eval()`. Prices resolve through an ordered chain of `PriceProvider` adapters and are frozen onto the job. Values that cannot be sourced are excluded from arithmetic and reported as gaps rather than defaulted.

**Tech Stack:** Python 3.13 · pydantic 2.12 · PyYAML 6.0 · httpx · pytest 9 · pytest-cov

**Spec:** `docs/superpowers/specs/2026-08-09-builder-estimator-core-design.md`

**Out of scope for this plan (Plan 2):** SQLAlchemy persistence, job revisions in the DB, Flask routes, Jinja templates, HTMX, the proposal PDF. Plan 1 ends at a CLI that prints a complete bid and a lineage table from a JSON job file.

## Global Constraints

Every task's requirements implicitly include these. They are copied verbatim from the spec.

- **All monetary values use `Decimal`. Never `float`.** Quantities are `Decimal` too, so no float creeps into a cost by multiplication.
- **`engine/` must never import `flask`, `sqlalchemy`, or `webapp`.** Enforced by a test in Task 1.
- **`eval()` and `exec()` are never used.** Formulas go through `engine/expr.py`.
- **Confidence `seed` and `unresolved` are excluded from all math**, never averaged, defaulted, or zero-filled. A missing number is a visible hole with a name.
- **Staleness is orthogonal to confidence.** A `confirmed` price older than `staleness_days` (default 90) is still included, but flagged STALE and lowers the quality score.
- **Price is computed by division from margin**, never markup multiplication: `price = break_even / (1 - margin)`.
- **`annual_overhead` and `annual_billable_hours` have no defaults and no fallbacks.** Blank means the roll-up halts at `direct_cost` and renders "COST ONLY — not a price".
- **No network access in the default test suite.** Provider tests use recorded fixtures.
- Python 3.13. Line length 100. Type hints on all public functions.

---

## File Structure

| File | Responsibility |
|---|---|
| `pyproject.toml` | Package metadata, pinned deps, pytest config |
| `engine/expr.py` | Whitelist AST parse + evaluate. No other module parses expressions. |
| `engine/models/price.py` | `PriceRef`, `BurdenStack`, `PriceContext`, confidence semantics |
| `engine/models/assembly.py` | `Assembly`, `InputSpec`, `MaterialSpec`, `LaborSpec` |
| `engine/models/job.py` | `Job`, `WorkItem`, `MaterialLine`, `LaborLine`, `JobSettings` |
| `engine/models/rollup.py` | `Rollup`, `Gap`, `GapReport`, `QualityScore` |
| `engine/packs.py` | Load YAML → `Assembly`, validate expressions, compute `pack_hash` |
| `engine/takeoff.py` | `(assembly, inputs)` → quantities with waste and rounding |
| `engine/providers/base.py` | `PriceProvider` protocol, `ProviderChain` resolution order |
| `engine/providers/local_book.py` | CSV price book → `PriceRef` |
| `engine/providers/bls_labor.py` | BLS OEWS wage by SOC × metro |
| `engine/providers/bls_ppi.py` | PPI index escalation of book costs |
| `engine/providers/onebuild.py` | 1build stub behind the same interface |
| `engine/pricing.py` | Takeoff quantities × chain → `MaterialLine[]` |
| `engine/labor.py` | Labor quantities × burden × wage → `LaborLine[]` |
| `engine/rollup.py` | The economics chain and the honesty gate |
| `engine/quality.py` | Gaps, staleness, degraded, data-quality score |
| `data/assemblies/**.yaml` | Trade packs (content, git-versioned) |
| `data/price_book.template.csv` | Seed price book |
| `data/zip_cbsa.csv` | ZIP → CBSA crosswalk for metro resolution |
| `cli/validate_packs.py` | Pack validation gate |
| `cli/estimate.py` | Job JSON → printed bid + lineage |

Files split by responsibility, not layer. `pricing.py` and `labor.py` are separate because they resolve different provider methods and fail differently.

---

## Deviations from the spec

Two gaps surfaced while decomposing. Both are implemented here and **must be back-ported into the spec** as part of Task 5 and Task 9.

1. **Material rounding.** The spec applies waste but never says how fractional quantities resolve. You cannot buy 0.4 of a stud. `MaterialSpec` gains `rounding: up | none | quarter` (default `up`). Discrete units round up after waste; concrete rounds to the quarter yard; continuous units may round none.
2. **Margin bound.** `price = break_even / (1 - margin)` diverges as margin approaches 1. `target_margin_pct` is validated to `0 <= m < 0.95` at settings-construction time, with a named error rather than an overflow.

---

### Task 1: Project scaffold and the architecture guard

**Files:**
- Create: `pyproject.toml`, `engine/__init__.py`, `engine/models/__init__.py`, `engine/providers/__init__.py`, `cli/__init__.py`, `tests/__init__.py`
- Test: `tests/test_architecture.py`

**Interfaces:**
- Consumes: nothing.
- Produces: an installed `buildersim` package; `pytest` runnable from the repo root.

- [ ] **Step 1: Write the failing test**

`tests/test_architecture.py`:

```python
"""The engine must stay pure. This test is the enforcement, not a convention."""
import ast
import pathlib

ENGINE = pathlib.Path(__file__).resolve().parent.parent / "engine"
FORBIDDEN = {"flask", "sqlalchemy", "webapp"}


def _imported_roots(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_engine_imports_no_web_or_orm():
    offenders = {}
    for path in ENGINE.rglob("*.py"):
        bad = _imported_roots(path) & FORBIDDEN
        if bad:
            offenders[str(path.relative_to(ENGINE))] = sorted(bad)
    assert offenders == {}, f"engine/ must stay pure, found: {offenders}"


def test_engine_package_is_importable():
    import engine

    assert engine is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_architecture.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine'`

- [ ] **Step 3: Write minimal implementation**

`pyproject.toml`:

```toml
[project]
name = "buildersim"
version = "0.1.0"
description = "Traceable construction estimating engine"
requires-python = ">=3.13"
dependencies = [
    "pydantic==2.12.5",
    "PyYAML==6.0.3",
    "httpx==0.28.1",
]

[project.optional-dependencies]
dev = ["pytest==9.0.2", "pytest-cov==7.0.0"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools]
packages = ["engine", "engine.models", "engine.providers", "cli"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q --strict-markers"
markers = ["network: hits live endpoints; excluded by default"]
```

Create empty `__init__.py` in `engine/`, `engine/models/`, `engine/providers/`, `cli/`, `tests/`.

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"
pytest tests/test_architecture.py -v
```
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml engine cli tests
git commit -m "chore: scaffold package and add engine purity guard"
```

---

### Task 2: The expression evaluator

The single most security- and correctness-sensitive module. Everything downstream trusts it.

**Files:**
- Create: `engine/expr.py`
- Test: `tests/test_expr.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `compile_expr(src: str, allowed_names: set[str]) -> CompiledExpr`
  - `CompiledExpr.evaluate(values: dict[str, Decimal]) -> Decimal`
  - `ExpressionError(ValueError)`

- [ ] **Step 1: Write the failing test**

`tests/test_expr.py`:

```python
from decimal import Decimal

import pytest

from engine.expr import ExpressionError, compile_expr


def _ev(src: str, **values) -> Decimal:
    names = set(values)
    return compile_expr(src, names).evaluate({k: Decimal(str(v)) for k, v in values.items()})


def test_arithmetic_returns_decimal():
    result = _ev("length_ft * 3", length_ft=20)
    assert result == Decimal("60")
    assert isinstance(result, Decimal)


def test_whitelisted_function():
    assert _ev("ceil(length_ft * 12 / spacing_in) + 1", length_ft=20, spacing_in=16) == Decimal("16")


def test_unknown_name_rejected_at_compile_time():
    with pytest.raises(ExpressionError, match="unknown name 'width_ft'"):
        compile_expr("width_ft * 2", {"length_ft"})


def test_attribute_access_rejected():
    with pytest.raises(ExpressionError):
        compile_expr("length_ft.__class__", {"length_ft"})


def test_disallowed_call_rejected():
    with pytest.raises(ExpressionError):
        compile_expr("__import__('os').system('echo hi')", {"length_ft"})


def test_huge_exponent_rejected():
    with pytest.raises(ExpressionError, match="exponent"):
        compile_expr("9 ** 9 ** 9", set())


def test_division_by_zero_is_expression_error():
    with pytest.raises(ExpressionError, match="division by zero"):
        _ev("length_ft / 0", length_ft=20)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_expr.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.expr'`

- [ ] **Step 3: Write minimal implementation**

`engine/expr.py`:

```python
"""Whitelist AST expression evaluator for assembly pack formulas.

eval() and exec() are never used. Anything not explicitly permitted raises
ExpressionError at compile time, so a malformed pack fails at load rather
than mid-bid.
"""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from decimal import Decimal, DivisionByZero, InvalidOperation

MAX_EXPONENT = 32


class ExpressionError(ValueError):
    """Raised for any expression that is unparseable, unsafe, or invalid."""


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


ALLOWED_FUNCS = {
    "ceil": lambda x: Decimal(math.ceil(_d(x))),
    "floor": lambda x: Decimal(math.floor(_d(x))),
    "round": lambda x, n=0: round(_d(x), int(n)),
    "min": lambda *a: min(_d(v) for v in a),
    "max": lambda *a: max(_d(v) for v in a),
    "abs": lambda x: abs(_d(x)),
    "sqrt": lambda x: _d(x).sqrt(),
}

ALLOWED_NODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp,
    ast.Call, ast.Compare, ast.IfExp,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.UAdd, ast.USub,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)

_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}

_CMPOPS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
}


@dataclass(frozen=True)
class CompiledExpr:
    source: str
    tree: ast.Expression
    names: frozenset[str]

    def evaluate(self, values: dict[str, Decimal]) -> Decimal:
        missing = self.names - set(values)
        if missing:
            raise ExpressionError(f"missing values {sorted(missing)} for {self.source!r}")
        try:
            return _eval_node(self.tree.body, values)
        except (DivisionByZero, ZeroDivisionError) as exc:
            raise ExpressionError(f"division by zero in {self.source!r}") from exc
        except InvalidOperation as exc:
            raise ExpressionError(f"invalid operation in {self.source!r}: {exc}") from exc


def compile_expr(src: str, allowed_names: set[str]) -> CompiledExpr:
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"cannot parse {src!r}: {exc}") from exc

    used: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise ExpressionError(f"{type(node).__name__} is not permitted in {src!r}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCS:
                raise ExpressionError(f"disallowed call in {src!r}")
            if node.keywords:
                raise ExpressionError(f"keyword arguments are not permitted in {src!r}")
        elif isinstance(node, ast.Name):
            if node.id in ALLOWED_FUNCS:
                continue
            if node.id not in allowed_names:
                raise ExpressionError(f"unknown name {node.id!r} in {src!r}")
            used.add(node.id)
        elif isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ExpressionError(f"only numeric literals are permitted in {src!r}")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            right = node.right
            if not isinstance(right, ast.Constant) or abs(right.value) > MAX_EXPONENT:
                raise ExpressionError(f"exponent must be a constant <= {MAX_EXPONENT} in {src!r}")

    return CompiledExpr(source=src, tree=tree, names=frozenset(used))


def _eval_node(node: ast.AST, values: dict[str, Decimal]) -> Decimal:
    if isinstance(node, ast.Constant):
        return _d(node.value)
    if isinstance(node, ast.Name):
        return _d(values[node.id])
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, values)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        return _BINOPS[type(node.op)](
            _eval_node(node.left, values), _eval_node(node.right, values)
        )
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, values)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval_node(comparator, values)
            if not _CMPOPS[type(op)](left, right):
                return Decimal(0)
            left = right
        return Decimal(1)
    if isinstance(node, ast.IfExp):
        chosen = node.body if _eval_node(node.test, values) else node.orelse
        return _eval_node(chosen, values)
    if isinstance(node, ast.Call):
        args = [_eval_node(a, values) for a in node.args]
        return _d(ALLOWED_FUNCS[node.func.id](*args))
    raise ExpressionError(f"unhandled node {type(node).__name__}")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_expr.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add engine/expr.py tests/test_expr.py
git commit -m "feat: add whitelist AST expression evaluator for pack formulas"
```

---

### Task 3: PriceRef — the traceability atom

**Files:**
- Create: `engine/models/price.py`
- Test: `tests/test_price_ref.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `PriceRef(value, unit, source, as_of, confidence, rule)` — frozen, with `.included: bool` and `.is_stale(today, window_days) -> bool`
  - `PriceRef.unresolved(unit, source, rule) -> PriceRef` classmethod
  - `BurdenStack` with `.multiplier: Decimal` and `.included: bool`
  - `PriceContext(site_zip, metro, as_of, staleness_days)`
  - `Confidence` literal type; `INCLUDED_CONFIDENCES` frozenset

- [ ] **Step 1: Write the failing test**

`tests/test_price_ref.py`:

```python
from datetime import date
from decimal import Decimal

from engine.models.price import BurdenStack, PriceRef


def _ref(**kw) -> PriceRef:
    base = dict(
        value=Decimal("4.28"), unit="ea", source="book:HomeDepot",
        as_of=date(2026, 8, 1), confidence="confirmed", rule="price book lookup",
    )
    return PriceRef(**{**base, **kw})


def test_confirmed_price_is_included():
    assert _ref().included is True


def test_seed_price_is_excluded():
    assert _ref(confidence="seed", value=None, as_of=None).included is False


def test_unresolved_price_is_excluded():
    ref = PriceRef.unresolved(unit="ea", source="chain", rule="no provider answered")
    assert ref.included is False
    assert ref.value is None
    assert ref.confidence == "unresolved"


def test_escalated_price_is_included():
    assert _ref(confidence="escalated").included is True


def test_staleness_is_independent_of_confidence():
    ref = _ref(as_of=date(2026, 1, 1))
    assert ref.is_stale(date(2026, 8, 9), 90) is True
    assert ref.included is True, "stale prices still count; they only lower the score"


def test_price_ref_is_frozen():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _ref().value = Decimal("99")


def test_burden_multiplier():
    burden = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp="0.12",
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    assert burden.multiplier == Decimal("1.2895")
    assert burden.included is True


def test_burden_with_unresolved_component_is_excluded():
    burden = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp=None,
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    assert burden.included is False
    assert burden.multiplier is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_price_ref.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.models.price'`

- [ ] **Step 3: Write minimal implementation**

`engine/models/price.py`:

```python
"""The traceability atom. Every monetary value in the system carries a PriceRef."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

Confidence = Literal["confirmed", "escalated", "seed", "unresolved"]

#: Only these confidences participate in arithmetic. This frozenset is the
#: single enforcement point for the spec's exclusion rule.
INCLUDED_CONFIDENCES = frozenset({"confirmed", "escalated"})


class PriceRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: Decimal | None
    unit: str
    source: str
    as_of: date | None
    confidence: Confidence
    rule: str

    @property
    def included(self) -> bool:
        """True when this value may participate in arithmetic."""
        return self.confidence in INCLUDED_CONFIDENCES and self.value is not None

    def is_stale(self, today: date, window_days: int) -> bool:
        if self.as_of is None:
            return False
        return (today - self.as_of).days > window_days

    @classmethod
    def unresolved(cls, unit: str, source: str, rule: str) -> PriceRef:
        return cls(
            value=None, unit=unit, source=source, as_of=None,
            confidence="unresolved", rule=rule,
        )


class BurdenStack(BaseModel):
    """Labor burden components as fractions of base wage.

    workers_comp is rated per trade and therefore keyed by SOC code upstream,
    never applied as a single company-wide figure.
    """

    model_config = ConfigDict(frozen=True)

    fica: PriceRef
    futa_suta: PriceRef
    workers_comp: PriceRef
    general_liability: PriceRef
    benefits: PriceRef

    @property
    def components(self) -> tuple[PriceRef, ...]:
        return (self.fica, self.futa_suta, self.workers_comp,
                self.general_liability, self.benefits)

    @property
    def included(self) -> bool:
        return all(c.included for c in self.components)

    @property
    def multiplier(self) -> Decimal | None:
        if not self.included:
            return None
        return Decimal(1) + sum((c.value for c in self.components), Decimal(0))

    @classmethod
    def flat(cls, *, fica, futa_suta, workers_comp, general_liability,
             benefits, as_of: date) -> BurdenStack:
        """Build from plain strings. None yields an unresolved component."""

        def ref(name: str, raw) -> PriceRef:
            if raw is None:
                return PriceRef.unresolved(
                    unit="fraction", source="settings",
                    rule=f"{name} not configured",
                )
            return PriceRef(
                value=Decimal(str(raw)), unit="fraction", source="settings:burden",
                as_of=as_of, confidence="confirmed",
                rule=f"{name} configured as fraction of base wage",
            )

        return cls(
            fica=ref("fica", fica),
            futa_suta=ref("futa_suta", futa_suta),
            workers_comp=ref("workers_comp", workers_comp),
            general_liability=ref("general_liability", general_liability),
            benefits=ref("benefits", benefits),
        )


class PriceContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    site_zip: str
    metro: str | None
    as_of: date
    staleness_days: int = 90
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_price_ref.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add engine/models/price.py tests/test_price_ref.py
git commit -m "feat: add PriceRef traceability atom and burden stack"
```

---

### Task 4: Assembly models and the pack loader

**Files:**
- Create: `engine/models/assembly.py`, `engine/packs.py`
- Test: `tests/test_packs.py`, `tests/fixtures/packs/good_wall.yaml`, `tests/fixtures/packs/bad_formula.yaml`

**Interfaces:**
- Consumes: `engine.expr.compile_expr`, `ExpressionError`.
- Produces:
  - `Assembly` with fields `id, trade, name, version, unit, inputs, materials, labor, steps, pack_hash`
  - `InputSpec(key, label, unit, type, default, min, choices)`
  - `MaterialSpec(sku, qty, waste_pct, rounding)`
  - `LaborSpec(trade, soc, productivity_hr_per, quantity)`
  - `load_pack(path: Path) -> Assembly`
  - `load_all(directory: Path) -> dict[str, Assembly]`
  - `PackError(ValueError)`

- [ ] **Step 1: Write the failing test**

`tests/fixtures/packs/good_wall.yaml`:

```yaml
id: framing.wall.interior
trade: framing
name: Interior wall — wood stud
version: 1
unit: wall
inputs:
  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}
  - {key: height_ft,  label: Wall height,  unit: ft, type: number, default: 9}
  - {key: spacing_in, label: Stud spacing, type: choice, choices: [12, 16, 24], default: 16}
materials:
  - {sku: 2X4-STUD,  qty: "ceil(length_ft * 12 / spacing_in) + 1", waste_pct: 10}
  - {sku: 2X4-PLATE, qty: "length_ft * 3",                          waste_pct: 10, rounding: none}
labor:
  - {trade: carpenter, soc: "47-2031", productivity_hr_per: 0.045, quantity: "length_ft * height_ft"}
steps:
  - "Snap layout lines for the bottom plate; verify square to adjacent walls."
```

`tests/fixtures/packs/bad_formula.yaml` — identical to the above but with the first material qty set to `"ceil(width_ft * 12 / spacing_in)"` (`width_ft` is not a declared input).

`tests/test_packs.py`:

```python
import pathlib
from decimal import Decimal

import pytest

from engine.packs import PackError, load_all, load_pack

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "packs"


def test_loads_assembly_fields():
    a = load_pack(FIXTURES / "good_wall.yaml")
    assert a.id == "framing.wall.interior"
    assert a.trade == "framing"
    assert [i.key for i in a.inputs] == ["length_ft", "height_ft", "spacing_in"]
    assert a.materials[0].sku == "2X4-STUD"
    assert a.materials[0].waste_pct == Decimal("10")
    assert a.labor[0].soc == "47-2031"
    assert len(a.steps) == 1


def test_rounding_defaults_to_up():
    a = load_pack(FIXTURES / "good_wall.yaml")
    assert a.materials[0].rounding == "up"
    assert a.materials[1].rounding == "none"


def test_pack_hash_is_content_addressed_and_stable():
    a = load_pack(FIXTURES / "good_wall.yaml")
    b = load_pack(FIXTURES / "good_wall.yaml")
    assert a.pack_hash == b.pack_hash
    assert len(a.pack_hash) == 64


def test_unknown_name_in_formula_fails_at_load_time():
    with pytest.raises(PackError, match="unknown name 'width_ft'"):
        load_pack(FIXTURES / "bad_formula.yaml")


def test_load_all_keys_by_assembly_id():
    packs = load_all(FIXTURES)
    assert "framing.wall.interior" in packs


def test_unused_declared_input_is_rejected(tmp_path):
    src = (FIXTURES / "good_wall.yaml").read_text(encoding="utf-8")
    src = src.replace(
        "  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}",
        "  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}\n"
        "  - {key: unused_ft,  label: Unused,       unit: ft, type: number}",
    )
    path = tmp_path / "unused.yaml"
    path.write_text(src, encoding="utf-8")
    with pytest.raises(PackError, match="declared but never used"):
        load_pack(path)


def test_empty_steps_rejected(tmp_path):
    src = (FIXTURES / "good_wall.yaml").read_text(encoding="utf-8")
    src = src.split("steps:")[0] + "steps: []\n"
    path = tmp_path / "nosteps.yaml"
    path.write_text(src, encoding="utf-8")
    with pytest.raises(PackError, match="at least one step"):
        load_pack(path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_packs.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.packs'`

- [ ] **Step 3: Write minimal implementation**

`engine/models/assembly.py`:

```python
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Rounding = Literal["up", "none", "quarter"]


class InputSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    type: Literal["number", "choice"]
    unit: str | None = None
    default: Decimal | str | None = None
    min: Decimal | None = None
    choices: list[Decimal | str] | None = None


class MaterialSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    qty: str
    waste_pct: Decimal = Decimal("0")
    rounding: Rounding = "up"


class LaborSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc: str
    productivity_hr_per: Decimal = Field(gt=0)
    quantity: str


class Assembly(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    trade: str
    name: str
    version: int
    unit: str
    inputs: list[InputSpec]
    materials: list[MaterialSpec]
    labor: list[LaborSpec]
    steps: list[str]
    pack_hash: str

    @property
    def input_keys(self) -> set[str]:
        return {i.key for i in self.inputs}
```

`engine/packs.py`:

```python
"""Load and validate YAML assembly packs.

Every formula is compiled at load time, so a malformed pack fails at startup
rather than mid-bid.
"""
from __future__ import annotations

import hashlib
import pathlib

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

    keys = assembly.input_keys
    used: set[str] = set()
    for spec in assembly.materials:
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_packs.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add engine/models/assembly.py engine/packs.py tests/test_packs.py tests/fixtures
git commit -m "feat: add assembly models and validating pack loader"
```

---

### Task 5: Takeoff — inputs to quantities

**Files:**
- Create: `engine/takeoff.py`
- Modify: `docs/superpowers/specs/2026-08-09-builder-estimator-core-design.md` (back-port the `rounding` field into §6)
- Test: `tests/test_takeoff.py`

**Interfaces:**
- Consumes: `Assembly`, `MaterialSpec`, `engine.expr`.
- Produces:
  - `MaterialQty(sku, qty_net, qty_with_waste, waste_pct, rounding)`
  - `LaborQty(trade, soc, quantity, productivity_hr_per, hours)`
  - `TakeoffResult(materials: list[MaterialQty], labor: list[LaborQty])`
  - `takeoff(assembly, inputs, waste_pct_override=None) -> TakeoffResult`
  - `TakeoffError(ValueError)`

- [ ] **Step 1: Write the failing test**

`tests/test_takeoff.py`:

```python
import pathlib
from decimal import Decimal

import pytest

from engine.packs import load_pack
from engine.takeoff import TakeoffError, takeoff

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "packs"


@pytest.fixture
def wall():
    return load_pack(FIXTURES / "good_wall.yaml")


def test_stud_count_rounds_up_after_waste(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_net == Decimal("16")
    # 16 * 1.10 = 17.6 -> you cannot buy 0.6 of a stud
    assert studs.qty_with_waste == Decimal("18")


def test_continuous_material_is_not_rounded(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    plate = next(m for m in result.materials if m.sku == "2X4-PLATE")
    assert plate.qty_net == Decimal("60")
    assert plate.qty_with_waste == Decimal("66.0")


def test_labor_hours_are_quantity_times_productivity(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    line = result.labor[0]
    assert line.quantity == Decimal("180")
    assert line.hours == Decimal("8.100")


def test_default_is_applied_when_input_omitted(wall):
    result = takeoff(wall, {"length_ft": 20})
    assert result.labor[0].quantity == Decimal("180")


def test_missing_required_input_raises(wall):
    with pytest.raises(TakeoffError, match="length_ft"):
        takeoff(wall, {"height_ft": 9})


def test_value_outside_choices_raises(wall):
    with pytest.raises(TakeoffError, match="spacing_in"):
        takeoff(wall, {"length_ft": 20, "spacing_in": 18})


def test_value_below_min_raises(wall):
    with pytest.raises(TakeoffError, match="min"):
        takeoff(wall, {"length_ft": -5})


def test_waste_override_replaces_pack_waste(wall):
    result = takeoff(wall, {"length_ft": 20}, waste_pct_override=Decimal("0"))
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_with_waste == Decimal("16")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_takeoff.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.takeoff'`

- [ ] **Step 3: Write minimal implementation**

`engine/takeoff.py`:

```python
"""Turn user measurements into material and labor quantities."""
from __future__ import annotations

import math
from decimal import ROUND_CEILING, Decimal

from pydantic import BaseModel, ConfigDict

from engine.expr import ExpressionError, compile_expr
from engine.models.assembly import Assembly, InputSpec, Rounding

QUARTER = Decimal("0.25")


class TakeoffError(ValueError):
    """Raised when supplied inputs do not satisfy the assembly's contract."""


class MaterialQty(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    qty_net: Decimal
    qty_with_waste: Decimal
    waste_pct: Decimal
    rounding: Rounding


class LaborQty(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc: str
    quantity: Decimal
    productivity_hr_per: Decimal
    hours: Decimal


class TakeoffResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    materials: list[MaterialQty]
    labor: list[LaborQty]


def _coerce(spec: InputSpec, raw) -> Decimal:
    try:
        value = Decimal(str(raw))
    except Exception as exc:
        raise TakeoffError(f"input {spec.key!r} must be numeric, got {raw!r}") from exc
    if spec.min is not None and value < spec.min:
        raise TakeoffError(f"input {spec.key!r} is below min {spec.min}, got {value}")
    if spec.type == "choice":
        allowed = [Decimal(str(c)) for c in (spec.choices or [])]
        if value not in allowed:
            raise TakeoffError(f"input {spec.key!r} must be one of {allowed}, got {value}")
    return value


def _resolve_inputs(assembly: Assembly, inputs: dict) -> dict[str, Decimal]:
    resolved: dict[str, Decimal] = {}
    for spec in assembly.inputs:
        if spec.key in inputs and inputs[spec.key] is not None:
            resolved[spec.key] = _coerce(spec, inputs[spec.key])
        elif spec.default is not None:
            resolved[spec.key] = _coerce(spec, spec.default)
        else:
            raise TakeoffError(f"input {spec.key!r} is required and has no default")
    return resolved


def _apply_rounding(qty: Decimal, rounding: Rounding) -> Decimal:
    if rounding == "up":
        return Decimal(math.ceil(qty))
    if rounding == "quarter":
        return (qty / QUARTER).quantize(Decimal(1), rounding=ROUND_CEILING) * QUARTER
    return qty


def takeoff(
    assembly: Assembly,
    inputs: dict,
    waste_pct_override: Decimal | None = None,
) -> TakeoffResult:
    values = _resolve_inputs(assembly, inputs)
    keys = assembly.input_keys

    materials: list[MaterialQty] = []
    for spec in assembly.materials:
        try:
            qty_net = compile_expr(spec.qty, keys).evaluate(values)
        except ExpressionError as exc:
            raise TakeoffError(f"material {spec.sku}: {exc}") from exc
        waste = spec.waste_pct if waste_pct_override is None else waste_pct_override
        gross = qty_net * (Decimal(1) + waste / Decimal(100))
        materials.append(
            MaterialQty(
                sku=spec.sku,
                qty_net=qty_net,
                qty_with_waste=_apply_rounding(gross, spec.rounding),
                waste_pct=waste,
                rounding=spec.rounding,
            )
        )

    labor: list[LaborQty] = []
    for spec in assembly.labor:
        try:
            quantity = compile_expr(spec.quantity, keys).evaluate(values)
        except ExpressionError as exc:
            raise TakeoffError(f"labor {spec.trade}: {exc}") from exc
        labor.append(
            LaborQty(
                trade=spec.trade,
                soc=spec.soc,
                quantity=quantity,
                productivity_hr_per=spec.productivity_hr_per,
                hours=quantity * spec.productivity_hr_per,
            )
        )

    return TakeoffResult(materials=materials, labor=labor)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_takeoff.py -v`
Expected: 8 passed

- [ ] **Step 5: Back-port the rounding field into the spec**

In `docs/superpowers/specs/2026-08-09-builder-estimator-core-design.md` §6, add `rounding` to the assembly YAML vocabulary and add this paragraph under the format block:

```markdown
`rounding` (`up` | `none` | `quarter`, default `up`) is applied **after** waste.
Discrete materials round up — you cannot buy 0.6 of a stud. Continuous
materials measured in linear feet may use `none`. Concrete uses `quarter` to
match how ready-mix is actually ordered.
```

- [ ] **Step 6: Commit**

```bash
git add engine/takeoff.py tests/test_takeoff.py docs/superpowers/specs
git commit -m "feat: add takeoff with waste and rounding; back-port rounding to spec"
```

---

### Task 6: Provider interface and the local price book

**Files:**
- Create: `engine/providers/base.py`, `engine/providers/local_book.py`, `data/price_book.template.csv`
- Test: `tests/test_local_book.py`, `tests/fixtures/price_book.csv`

**Interfaces:**
- Consumes: `PriceRef`, `PriceContext`.
- Produces:
  - `PriceProvider` protocol with `name: str`, `material(sku, ctx) -> PriceRef | None`, `labor(soc, ctx) -> PriceRef | None`
  - `ProviderChain(providers)` with `.material(sku, ctx) -> PriceRef` and `.labor(soc, ctx) -> PriceRef` (never `None`; falls through to `PriceRef.unresolved`)
  - `LocalBookProvider.from_csv(path) -> LocalBookProvider`, attribute `.rows: dict[str, BookRow]`
  - `BookRow(sku, item, unit, cost, supplier, quoted_on, confidence)`

- [ ] **Step 1: Write the failing test**

`tests/fixtures/price_book.csv`:

```csv
sku,item,unit,cost,supplier,quoted_on,confidence
2X4-STUD,2x4x8 SPF stud,ea,4.28,HomeDepot,2026-08-01,confirmed
2X4-PLATE,2x4 SPF plate,lf,1.12,HomeDepot,2026-08-01,confirmed
CONC-B,Concrete 3000psi,cy,,,,seed
DW-12,1/2" drywall 4x8,sheet,16.95,Local,2026-01-05,confirmed
```

`tests/test_local_book.py`:

```python
import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider

BOOK = pathlib.Path(__file__).parent / "fixtures" / "price_book.csv"
CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_days=90)


def test_confirmed_row_resolves():
    ref = LocalBookProvider.from_csv(BOOK).material("2X4-STUD", CTX)
    assert ref.value == Decimal("4.28")
    assert ref.unit == "ea"
    assert ref.confidence == "confirmed"
    assert ref.source == "book:HomeDepot"
    assert ref.as_of == date(2026, 8, 1)


def test_seed_row_resolves_as_seed_and_is_excluded():
    ref = LocalBookProvider.from_csv(BOOK).material("CONC-B", CTX)
    assert ref.confidence == "seed"
    assert ref.included is False


def test_unknown_sku_returns_none_so_the_chain_can_continue():
    assert LocalBookProvider.from_csv(BOOK).material("NOPE-1", CTX) is None


def test_stale_row_is_included_but_flagged():
    ref = LocalBookProvider.from_csv(BOOK).material("DW-12", CTX)
    assert ref.included is True
    assert ref.is_stale(CTX.as_of, CTX.staleness_days) is True


def test_book_provides_no_labor():
    assert LocalBookProvider.from_csv(BOOK).labor("47-2031", CTX) is None


def test_chain_falls_through_to_unresolved():
    chain = ProviderChain([LocalBookProvider.from_csv(BOOK)])
    ref = chain.material("NOPE-1", CTX)
    assert ref.confidence == "unresolved"
    assert ref.included is False


def test_chain_returns_first_non_none():
    class Always:
        name = "always"

        def material(self, sku, ctx):
            from engine.models.price import PriceRef

            return PriceRef(
                value=Decimal("1.00"), unit="ea", source="always",
                as_of=ctx.as_of, confidence="confirmed", rule="test",
            )

        def labor(self, soc, ctx):
            return None

    chain = ProviderChain([Always(), LocalBookProvider.from_csv(BOOK)])
    assert chain.material("2X4-STUD", CTX).value == Decimal("1.00")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_local_book.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.providers.base'`

- [ ] **Step 3: Write minimal implementation**

`engine/providers/base.py`:

```python
"""The PriceProvider interface and the ordered resolution chain."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from engine.models.price import PriceContext, PriceRef


@runtime_checkable
class PriceProvider(Protocol):
    name: str

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        """Return a PriceRef, or None if this provider cannot answer."""

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        """Return a PriceRef, or None if this provider cannot answer."""


class ProviderChain:
    """Resolves through providers in order. Never returns None.

    Exhausting the chain yields an unresolved PriceRef, which is excluded
    from arithmetic and reported as a gap.
    """

    def __init__(self, providers: list[PriceProvider]) -> None:
        self.providers = providers

    def material(self, sku: str, ctx: PriceContext) -> PriceRef:
        for provider in self.providers:
            ref = provider.material(sku, ctx)
            if ref is not None:
                return ref
        return PriceRef.unresolved(
            unit="?", source="chain",
            rule=f"no provider returned a price for sku {sku!r}",
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef:
        for provider in self.providers:
            ref = provider.labor(soc, ctx)
            if ref is not None:
                return ref
        return PriceRef.unresolved(
            unit="hr", source="chain",
            rule=f"no provider returned a wage for SOC {soc!r}",
        )
```

`engine/providers/local_book.py`:

```python
"""User-owned CSV price book."""
from __future__ import annotations

import csv
import pathlib
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from engine.models.price import PriceContext, PriceRef


class BookRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    item: str
    unit: str
    cost: Decimal | None
    supplier: str | None
    quoted_on: date | None
    confidence: str


class LocalBookProvider:
    name = "book"

    def __init__(self, rows: dict[str, BookRow]) -> None:
        self.rows = rows

    @classmethod
    def from_csv(cls, path: pathlib.Path) -> LocalBookProvider:
        rows: dict[str, BookRow] = {}
        with pathlib.Path(path).open(newline="", encoding="utf-8-sig") as fh:
            for raw in csv.DictReader(fh):
                sku = (raw.get("sku") or "").strip()
                if not sku:
                    continue
                cost_raw = (raw.get("cost") or "").strip()
                quoted_raw = (raw.get("quoted_on") or "").strip()
                rows[sku] = BookRow(
                    sku=sku,
                    item=(raw.get("item") or "").strip(),
                    unit=(raw.get("unit") or "").strip(),
                    cost=Decimal(cost_raw) if cost_raw else None,
                    supplier=(raw.get("supplier") or "").strip() or None,
                    quoted_on=(
                        datetime.strptime(quoted_raw, "%Y-%m-%d").date()
                        if quoted_raw else None
                    ),
                    confidence=(raw.get("confidence") or "seed").strip() or "seed",
                )
        return cls(rows)

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        row = self.rows.get(sku)
        if row is None:
            return None
        if row.cost is None or row.quoted_on is None or row.confidence == "seed":
            return PriceRef(
                value=None, unit=row.unit or "?", source="book:seed", as_of=None,
                confidence="seed",
                rule=f"{sku} is a template seed row with no confirmed cost",
            )
        return PriceRef(
            value=row.cost,
            unit=row.unit,
            source=f"book:{row.supplier}" if row.supplier else "book",
            as_of=row.quoted_on,
            confidence="confirmed",
            rule=f"price book row for {sku}, quoted {row.quoted_on.isoformat()}",
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        return None
```

`data/price_book.template.csv` — every row ships as a seed:

```csv
sku,item,unit,cost,supplier,quoted_on,confidence
2X4-STUD,2x4x8 SPF stud,ea,,,,seed
2X4-PLATE,2x4 SPF plate,lf,,,,seed
2X6-STUD,2x6x8 SPF stud,ea,,,,seed
LVL-HDR,LVL header 1.75x9.5,lf,,,,seed
JOIST-2X10,2x10 SPF joist,lf,,,,seed
SHEATH-OSB,7/16 OSB sheathing 4x8,sheet,,,,seed
DW-12,1/2 in drywall 4x8,sheet,,,,seed
DW-58,5/8 in type X drywall 4x8,sheet,,,,seed
DW-MUD,All purpose joint compound,box,,,,seed
DW-TAPE,Paper joint tape,roll,,,,seed
DW-SCREW,Drywall screws 1-1/4,box,,,,seed
PAINT-PRIME,Interior primer,gal,,,,seed
PAINT-FINISH,Interior latex finish,gal,,,,seed
CONC-3000,Ready mix 3000 psi,cy,,,,seed
REBAR-4,#4 rebar 20 ft,ea,,,,seed
FORM-2X8,2x8 form lumber,lf,,,,seed
VAPOR-6,6 mil vapor barrier,sf,,,,seed
GRAVEL-BASE,Crushed base rock,cy,,,,seed
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_local_book.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add engine/providers tests/test_local_book.py tests/fixtures/price_book.csv data/price_book.template.csv
git commit -m "feat: add provider interface, resolution chain, and local price book"
```

---

### Task 7: Material pricing

**Files:**
- Create: `engine/models/job.py` (MaterialLine only for now), `engine/pricing.py`
- Test: `tests/test_pricing.py`

**Interfaces:**
- Consumes: `MaterialQty`, `ProviderChain`, `PriceContext`.
- Produces:
  - `MaterialLine(sku, description, qty, unit, waste_pct, unit_cost: PriceRef, extended: Decimal | None)`
  - `price_materials(quantities: list[MaterialQty], chain: ProviderChain, ctx: PriceContext) -> list[MaterialLine]`

- [ ] **Step 1: Write the failing test**

`tests/test_pricing.py`:

```python
import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.takeoff import MaterialQty

BOOK = pathlib.Path(__file__).parent / "fixtures" / "price_book.csv"
CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_days=90)


def _chain():
    return ProviderChain([LocalBookProvider.from_csv(BOOK)])


def _qty(sku: str, n: str) -> MaterialQty:
    return MaterialQty(
        sku=sku, qty_net=Decimal(n), qty_with_waste=Decimal(n),
        waste_pct=Decimal("0"), rounding="up",
    )


def test_extended_is_qty_times_unit_cost():
    lines = price_materials([_qty("2X4-STUD", "18")], _chain(), CTX)
    assert lines[0].extended == Decimal("77.04")
    assert lines[0].unit == "ea"


def test_seed_price_produces_no_extended():
    lines = price_materials([_qty("CONC-B", "5")], _chain(), CTX)
    assert lines[0].unit_cost.confidence == "seed"
    assert lines[0].extended is None


def test_unresolved_sku_produces_no_extended():
    lines = price_materials([_qty("NOPE-1", "5")], _chain(), CTX)
    assert lines[0].unit_cost.confidence == "unresolved"
    assert lines[0].extended is None


def test_extended_is_decimal_not_float():
    lines = price_materials([_qty("2X4-PLATE", "66")], _chain(), CTX)
    assert isinstance(lines[0].extended, Decimal)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_pricing.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.pricing'`

- [ ] **Step 3: Write minimal implementation**

`engine/models/job.py` (first slice — extended in Tasks 8 and 9):

```python
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from engine.models.price import BurdenStack, PriceRef


class MaterialLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    description: str
    qty: Decimal
    unit: str
    waste_pct: Decimal
    unit_cost: PriceRef
    extended: Decimal | None


class LaborLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc_code: str
    quantity: Decimal
    productivity_hr_per: Decimal
    hours: Decimal
    base_wage: PriceRef
    burden: BurdenStack
    burdened_rate: Decimal | None
    extended: Decimal | None
```

`engine/pricing.py`:

```python
"""Resolve material quantities into costed lines.

A quantity whose price is not includable produces extended=None. It is never
zero-filled — see engine.quality for how the gap surfaces.
"""
from __future__ import annotations

from engine.models.job import MaterialLine
from engine.models.price import PriceContext
from engine.providers.base import ProviderChain
from engine.takeoff import MaterialQty

CENTS = "0.01"


def price_materials(
    quantities: list[MaterialQty],
    chain: ProviderChain,
    ctx: PriceContext,
) -> list[MaterialLine]:
    lines: list[MaterialLine] = []
    for qty in quantities:
        ref = chain.material(qty.sku, ctx)
        extended = None
        if ref.included:
            from decimal import Decimal

            extended = (qty.qty_with_waste * ref.value).quantize(Decimal(CENTS))
        description = _describe(chain, qty.sku)
        lines.append(
            MaterialLine(
                sku=qty.sku,
                description=description,
                qty=qty.qty_with_waste,
                unit=ref.unit,
                waste_pct=qty.waste_pct,
                unit_cost=ref,
                extended=extended,
            )
        )
    return lines


def _describe(chain: ProviderChain, sku: str) -> str:
    for provider in chain.providers:
        rows = getattr(provider, "rows", None)
        if rows and sku in rows and rows[sku].item:
            return rows[sku].item
    return sku
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_pricing.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add engine/models/job.py engine/pricing.py tests/test_pricing.py
git commit -m "feat: price material quantities through the provider chain"
```

---

### Task 8: Labor costing and burden

**Files:**
- Create: `engine/labor.py`
- Test: `tests/test_labor.py`

**Interfaces:**
- Consumes: `LaborQty`, `ProviderChain`, `BurdenStack`, `PriceContext`, `LaborLine`.
- Produces:
  - `price_labor(quantities, chain, burden_for_soc: Callable[[str], BurdenStack], ctx) -> list[LaborLine]`

- [ ] **Step 1: Write the failing test**

`tests/test_labor.py`:

```python
from datetime import date
from decimal import Decimal

from engine.labor import price_labor
from engine.models.price import BurdenStack, PriceContext, PriceRef
from engine.providers.base import ProviderChain
from engine.takeoff import LaborQty

CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_days=90)

FRAMING_BURDEN = BurdenStack.flat(
    fica="0.0765", futa_suta="0.019", workers_comp="0.12",
    general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
)
DRYWALL_BURDEN = BurdenStack.flat(
    fica="0.0765", futa_suta="0.019", workers_comp="0.06",
    general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
)


class WageProvider:
    name = "wages"

    def __init__(self, wages: dict[str, str]) -> None:
        self.wages = wages

    def material(self, sku, ctx):
        return None

    def labor(self, soc, ctx):
        if soc not in self.wages:
            return None
        return PriceRef(
            value=Decimal(self.wages[soc]), unit="hr", source=f"test:{soc}",
            as_of=ctx.as_of, confidence="confirmed", rule="fixture wage",
        )


def _qty(soc="47-2031", hours="8.1") -> LaborQty:
    return LaborQty(
        trade="carpenter", soc=soc, quantity=Decimal("180"),
        productivity_hr_per=Decimal("0.045"), hours=Decimal(hours),
    )


def test_burdened_rate_and_extended():
    chain = ProviderChain([WageProvider({"47-2031": "32.00"})])
    lines = price_labor([_qty()], chain, lambda soc: FRAMING_BURDEN, CTX)
    assert lines[0].burdened_rate == Decimal("41.26")   # 32.00 * 1.2895
    assert lines[0].extended == Decimal("334.21")       # 41.26 * 8.1


def test_workers_comp_varies_by_trade():
    chain = ProviderChain([WageProvider({"47-2031": "32.00", "47-2081": "32.00"})])
    framing = price_labor([_qty("47-2031")], chain, lambda soc: FRAMING_BURDEN, CTX)[0]
    drywall = price_labor([_qty("47-2081")], chain, lambda soc: DRYWALL_BURDEN, CTX)[0]
    assert framing.burdened_rate > drywall.burdened_rate, (
        "framing carries a higher comp rate; a global rate would misprice both"
    )


def test_unresolved_wage_produces_no_extended():
    chain = ProviderChain([WageProvider({})])
    lines = price_labor([_qty()], chain, lambda soc: FRAMING_BURDEN, CTX)
    assert lines[0].base_wage.confidence == "unresolved"
    assert lines[0].burdened_rate is None
    assert lines[0].extended is None


def test_unresolved_burden_component_blocks_the_line():
    incomplete = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp=None,
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    chain = ProviderChain([WageProvider({"47-2031": "32.00"})])
    lines = price_labor([_qty()], chain, lambda soc: incomplete, CTX)
    assert lines[0].extended is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_labor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.labor'`

- [ ] **Step 3: Write minimal implementation**

`engine/labor.py`:

```python
"""Burden the base wage and cost the labor lines.

Workers' compensation is rated per trade, so the burden stack is looked up by
SOC code rather than applied as a single company-wide figure.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from engine.models.job import LaborLine
from engine.models.price import BurdenStack, PriceContext
from engine.providers.base import ProviderChain
from engine.takeoff import LaborQty

CENTS = Decimal("0.01")


def price_labor(
    quantities: list[LaborQty],
    chain: ProviderChain,
    burden_for_soc: Callable[[str], BurdenStack],
    ctx: PriceContext,
) -> list[LaborLine]:
    lines: list[LaborLine] = []
    for qty in quantities:
        wage = chain.labor(qty.soc, ctx)
        burden = burden_for_soc(qty.soc)

        burdened_rate: Decimal | None = None
        extended: Decimal | None = None
        if wage.included and burden.included:
            burdened_rate = (wage.value * burden.multiplier).quantize(CENTS)
            extended = (burdened_rate * qty.hours).quantize(CENTS)

        lines.append(
            LaborLine(
                trade=qty.trade,
                soc_code=qty.soc,
                quantity=qty.quantity,
                productivity_hr_per=qty.productivity_hr_per,
                hours=qty.hours,
                base_wage=wage,
                burden=burden,
                burdened_rate=burdened_rate,
                extended=extended,
            )
        )
    return lines
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_labor.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add engine/labor.py tests/test_labor.py
git commit -m "feat: cost labor with per-trade burden stack"
```

---

### Task 9: The roll-up, the honesty gate, and the exclusion test

The most important task in the plan. Step 6 is the trust model made executable.

**Files:**
- Create: `engine/models/rollup.py`, `engine/rollup.py`
- Modify: `engine/models/job.py` (add `JobSettings`, `WorkItem`, `Job`), `docs/superpowers/specs/2026-08-09-builder-estimator-core-design.md` (back-port the margin bound into §5.3)
- Test: `tests/test_rollup.py`

**Interfaces:**
- Consumes: `MaterialLine`, `LaborLine`.
- Produces:
  - `JobSettings(overhead_method, annual_overhead, annual_billable_hours, overhead_pct, contingency_pct, target_margin_pct, material_tax_rate, labor_taxable, staleness_days)`
  - `WorkItem(id, assembly_id, pack_hash, name, inputs, waste_pct_override, material_lines, labor_lines, valid, error)`
  - `Job(id, name, client, site_zip, status, created_at, bid_date, work_items, settings, revision)`
  - `Rollup(material_cost, labor_cost, direct_cost, total_labor_hours, overhead_rate, overhead, contingency, break_even, margin_pct, price, equivalent_markup_pct, tax, total, cost_only, cost_only_reason)`
  - `rollup(job: Job) -> Rollup`

- [ ] **Step 1: Write the failing test**

`tests/test_rollup.py`:

```python
import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from engine.models.job import Job, JobSettings, MaterialLine, WorkItem
from engine.models.price import PriceRef
from engine.rollup import rollup


def _mat(extended: str | None, confidence: str = "confirmed") -> MaterialLine:
    return MaterialLine(
        sku="X", description="X", qty=Decimal("1"), unit="ea",
        waste_pct=Decimal("0"),
        unit_cost=PriceRef(
            value=Decimal(extended) if extended else None, unit="ea", source="test",
            as_of=date(2026, 8, 1) if extended else None,
            confidence=confidence, rule="test",
        ),
        extended=Decimal(extended) if extended else None,
    )


def _settings(**kw) -> JobSettings:
    base = dict(
        overhead_method="per_labor_hour",
        annual_overhead=Decimal("60000"),
        annual_billable_hours=Decimal("1500"),
        overhead_pct=None,
        contingency_pct=Decimal("0.05"),
        target_margin_pct=Decimal("0.25"),
        material_tax_rate=Decimal("0"),
        labor_taxable=False,
        staleness_days=90,
    )
    return JobSettings(**{**base, **kw})


def _job(material_lines, labor_lines=(), **kw) -> Job:
    return Job(
        id=uuid.uuid4(), name="Test", client=None, site_zip="97201",
        status="draft", created_at=datetime(2026, 8, 9, 12, 0), bid_date=None,
        work_items=[
            WorkItem(
                id=uuid.uuid4(), assembly_id="a.b", pack_hash="0" * 64, name="w",
                inputs={}, waste_pct_override=None,
                material_lines=list(material_lines), labor_lines=list(labor_lines),
                valid=True, error=None,
            )
        ],
        settings=_settings(**kw), revision=1,
    )


def test_price_is_break_even_divided_by_one_minus_margin():
    r = rollup(_job([_mat("1000.00")]))
    assert r.direct_cost == Decimal("1000.00")
    assert r.overhead == Decimal("0.00")            # no labor hours
    assert r.contingency == Decimal("50.00")
    assert r.break_even == Decimal("1050.00")
    assert r.price == Decimal("1400.00")            # 1050 / 0.75


def test_equivalent_markup_is_reported_alongside_margin():
    r = rollup(_job([_mat("1000.00")]))
    assert r.margin_pct == Decimal("0.25")
    assert r.equivalent_markup_pct.quantize(Decimal("0.0001")) == Decimal("0.3333")


def test_margin_round_trips():
    r = rollup(_job([_mat("1000.00")]))
    assert (r.price * (Decimal(1) - r.margin_pct)).quantize(Decimal("0.01")) == r.break_even


def test_blank_overhead_inputs_halt_at_direct_cost():
    r = rollup(_job([_mat("1000.00")], annual_overhead=None))
    assert r.cost_only is True
    assert "annual_overhead" in r.cost_only_reason
    assert r.direct_cost == Decimal("1000.00")
    assert r.price is None


def test_margin_at_or_above_ceiling_is_rejected():
    with pytest.raises(ValidationError):
        _settings(target_margin_pct=Decimal("0.95"))


def test_seed_line_does_not_change_the_total():
    with_seed = rollup(_job([_mat("1000.00"), _mat(None, confidence="seed")]))
    without = rollup(_job([_mat("1000.00")]))
    assert with_seed.total == without.total, (
        "an excluded price must not change the total in any way"
    )


def test_unresolved_line_does_not_change_the_total():
    with_gap = rollup(_job([_mat("1000.00"), _mat(None, confidence="unresolved")]))
    without = rollup(_job([_mat("1000.00")]))
    assert with_gap.total == without.total


def test_tax_applies_to_materials_only_when_labor_not_taxable():
    r = rollup(_job([_mat("1000.00")], material_tax_rate=Decimal("0.08")))
    assert r.tax == Decimal("80.00")
    assert r.total == r.price + r.tax
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_rollup.py -v`
Expected: FAIL — `ImportError: cannot import name 'JobSettings'`

- [ ] **Step 3: Write minimal implementation**

Append to `engine/models/job.py`:

```python
import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

MARGIN_CEILING = Decimal("0.95")


class JobSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    overhead_method: Literal["per_labor_hour", "pct_of_direct"]
    annual_overhead: Decimal | None
    annual_billable_hours: Decimal | None
    overhead_pct: Decimal | None
    contingency_pct: Decimal = Field(ge=0)
    target_margin_pct: Decimal = Field(ge=0)
    material_tax_rate: Decimal = Field(ge=0)
    labor_taxable: bool
    staleness_days: int = 90

    @field_validator("target_margin_pct")
    @classmethod
    def _bound_margin(cls, v: Decimal) -> Decimal:
        if v >= MARGIN_CEILING:
            raise ValueError(
                f"target_margin_pct must be below {MARGIN_CEILING}; "
                "price = break_even / (1 - margin) diverges as margin approaches 1"
            )
        return v


class WorkItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    assembly_id: str
    pack_hash: str
    name: str
    inputs: dict[str, Decimal | str]
    waste_pct_override: Decimal | None
    material_lines: list[MaterialLine]
    labor_lines: list[LaborLine]
    valid: bool
    error: str | None


class Job(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    name: str
    client: str | None
    site_zip: str
    status: Literal["draft", "bid", "won", "lost", "complete"]
    created_at: datetime
    bid_date: date | None
    work_items: list[WorkItem]
    settings: JobSettings
    revision: int
```

Add `from datetime import date` to the imports at the top of `engine/models/job.py`.

`engine/models/rollup.py`:

```python
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class Rollup(BaseModel):
    model_config = ConfigDict(frozen=True)

    material_cost: Decimal
    labor_cost: Decimal
    direct_cost: Decimal
    total_labor_hours: Decimal
    overhead_rate: Decimal | None
    overhead: Decimal | None
    contingency: Decimal | None
    break_even: Decimal | None
    margin_pct: Decimal | None
    price: Decimal | None
    equivalent_markup_pct: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    cost_only: bool
    cost_only_reason: str | None
```

`engine/rollup.py`:

```python
"""The economics chain.

direct -> overhead -> contingency -> break_even -> price -> tax -> total

Price is computed by DIVISION from margin. Multiplying by a markup is a
different and smaller number, and conflating the two is the most expensive
arithmetic error in the trades.
"""
from __future__ import annotations

from decimal import Decimal

from engine.models.job import Job
from engine.models.rollup import Rollup

CENTS = Decimal("0.01")


def _sum_extended(lines) -> Decimal:
    """Sum only includable lines. Excluded lines contribute nothing at all."""
    return sum((ln.extended for ln in lines if ln.extended is not None), Decimal(0))


def _overhead_rate(job: Job) -> tuple[Decimal | None, str | None]:
    s = job.settings
    if s.overhead_method == "per_labor_hour":
        if s.annual_overhead is None:
            return None, "annual_overhead is not configured"
        if s.annual_billable_hours is None:
            return None, "annual_billable_hours is not configured"
        if s.annual_billable_hours == 0:
            return None, "annual_billable_hours is zero"
        return (s.annual_overhead / s.annual_billable_hours), None
    if s.overhead_pct is None:
        return None, "overhead_pct is not configured"
    return s.overhead_pct, None


def rollup(job: Job) -> Rollup:
    material_cost = Decimal(0)
    labor_cost = Decimal(0)
    total_hours = Decimal(0)

    for item in job.work_items:
        if not item.valid:
            continue
        material_cost += _sum_extended(item.material_lines)
        labor_cost += _sum_extended(item.labor_lines)
        total_hours += sum(
            (ln.hours for ln in item.labor_lines if ln.extended is not None),
            Decimal(0),
        )

    material_cost = material_cost.quantize(CENTS)
    labor_cost = labor_cost.quantize(CENTS)
    direct_cost = (material_cost + labor_cost).quantize(CENTS)

    rate, reason = _overhead_rate(job)
    if rate is None:
        return Rollup(
            material_cost=material_cost, labor_cost=labor_cost,
            direct_cost=direct_cost, total_labor_hours=total_hours,
            overhead_rate=None, overhead=None, contingency=None, break_even=None,
            margin_pct=None, price=None, equivalent_markup_pct=None,
            tax=None, total=None,
            cost_only=True,
            cost_only_reason=(
                f"COST ONLY - not a price: {reason}. "
                "No industry average is substituted."
            ),
        )

    s = job.settings
    overhead = (
        (total_hours * rate) if s.overhead_method == "per_labor_hour"
        else (direct_cost * rate)
    ).quantize(CENTS)
    contingency = ((direct_cost + overhead) * s.contingency_pct).quantize(CENTS)
    break_even = (direct_cost + overhead + contingency).quantize(CENTS)
    price = (break_even / (Decimal(1) - s.target_margin_pct)).quantize(CENTS)
    markup = (
        (price - break_even) / break_even if break_even else Decimal(0)
    )

    taxable = material_cost + (labor_cost if s.labor_taxable else Decimal(0))
    tax = (taxable * s.material_tax_rate).quantize(CENTS)

    return Rollup(
        material_cost=material_cost, labor_cost=labor_cost, direct_cost=direct_cost,
        total_labor_hours=total_hours, overhead_rate=rate, overhead=overhead,
        contingency=contingency, break_even=break_even,
        margin_pct=s.target_margin_pct, price=price,
        equivalent_markup_pct=markup, tax=tax, total=(price + tax).quantize(CENTS),
        cost_only=False, cost_only_reason=None,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_rollup.py -v`
Expected: 8 passed

- [ ] **Step 5: Back-port the margin bound into the spec**

In §5.3 of the spec, immediately after the roll-up chain block, add:

```markdown
`target_margin_pct` is bounded to `0 <= m < 0.95` at settings construction.
`price = break_even / (1 - margin)` diverges as margin approaches 1, and a
validation error naming the bound is far more useful than an overflow.
```

- [ ] **Step 6: Commit**

```bash
git add engine/models/job.py engine/models/rollup.py engine/rollup.py tests/test_rollup.py docs/superpowers/specs
git commit -m "feat: add roll-up economics, honesty gate, and exclusion invariant test"
```

---

### Task 10: Quality — gaps, staleness, degraded, score

**Files:**
- Create: `engine/quality.py`
- Modify: `engine/models/rollup.py` (add `Gap`, `GapReport`)
- Test: `tests/test_quality.py`

**Interfaces:**
- Consumes: `Job`, `PriceRef`.
- Produces:
  - `Gap(kind, where, detail)` where `kind` is `"unresolved" | "seed" | "stale" | "setting" | "invalid_item"`
  - `GapReport(gaps, resolved_lines, total_lines, stale_lines, score, degraded)`
  - `assess(job: Job, today: date) -> GapReport`

- [ ] **Step 1: Write the failing test**

`tests/test_quality.py`:

```python
import uuid
from datetime import date, datetime
from decimal import Decimal

from engine.models.job import Job, JobSettings, MaterialLine, WorkItem
from engine.models.price import PriceRef
from engine.quality import assess

TODAY = date(2026, 8, 9)


def _mat(confidence="confirmed", as_of=date(2026, 8, 1), source="book:HomeDepot") -> MaterialLine:
    value = Decimal("4.28") if confidence in {"confirmed", "escalated"} else None
    return MaterialLine(
        sku="2X4-STUD", description="stud", qty=Decimal("18"), unit="ea",
        waste_pct=Decimal("10"),
        unit_cost=PriceRef(
            value=value, unit="ea", source=source,
            as_of=as_of if value else None, confidence=confidence, rule="test",
        ),
        extended=(Decimal("77.04") if value else None),
    )


def _job(lines, **setting_overrides) -> Job:
    base = dict(
        overhead_method="per_labor_hour", annual_overhead=Decimal("60000"),
        annual_billable_hours=Decimal("1500"), overhead_pct=None,
        contingency_pct=Decimal("0.05"), target_margin_pct=Decimal("0.25"),
        material_tax_rate=Decimal("0"), labor_taxable=False, staleness_days=90,
    )
    return Job(
        id=uuid.uuid4(), name="T", client=None, site_zip="97201", status="draft",
        created_at=datetime(2026, 8, 9, 12, 0), bid_date=None,
        work_items=[
            WorkItem(
                id=uuid.uuid4(), assembly_id="a.b", pack_hash="0" * 64, name="w",
                inputs={}, waste_pct_override=None, material_lines=list(lines),
                labor_lines=[], valid=True, error=None,
            )
        ],
        settings=JobSettings(**{**base, **setting_overrides}), revision=1,
    )


def test_clean_job_scores_one():
    report = assess(_job([_mat()]), TODAY)
    assert report.gaps == []
    assert report.score == Decimal("1.00")
    assert report.degraded is False


def test_unresolved_line_becomes_a_gap():
    report = assess(_job([_mat(), _mat(confidence="unresolved")]), TODAY)
    kinds = [g.kind for g in report.gaps]
    assert "unresolved" in kinds
    assert report.resolved_lines == 1
    assert report.total_lines == 2
    assert report.score < Decimal("1.00")


def test_seed_line_becomes_a_gap():
    report = assess(_job([_mat(confidence="seed")]), TODAY)
    assert [g.kind for g in report.gaps] == ["seed"]


def test_stale_line_is_flagged_but_still_resolved():
    report = assess(_job([_mat(as_of=date(2026, 1, 1))]), TODAY)
    assert report.stale_lines == 1
    assert report.resolved_lines == 1
    assert [g.kind for g in report.gaps] == ["stale"]
    assert report.score < Decimal("1.00")


def test_missing_overhead_setting_is_a_gap():
    report = assess(_job([_mat()], annual_overhead=None), TODAY)
    assert any(g.kind == "setting" for g in report.gaps)


def test_degraded_is_derived_from_source_strings():
    report = assess(_job([_mat(source="cache:book:HomeDepot")]), TODAY)
    assert report.degraded is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_quality.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.quality'`

- [ ] **Step 3: Write minimal implementation**

Append to `engine/models/rollup.py`:

```python
from typing import Literal

GapKind = Literal["unresolved", "seed", "stale", "setting", "invalid_item"]


class Gap(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: GapKind
    where: str
    detail: str


class GapReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    gaps: list[Gap]
    resolved_lines: int
    total_lines: int
    stale_lines: int
    score: Decimal
    degraded: bool
```

`engine/quality.py`:

```python
"""Compute gaps and the data-quality score.

The score is computed from actual gaps, never asserted. `degraded` is derived
from the source strings already on the lines rather than stored, so it cannot
drift out of sync with the data it describes.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from engine.models.job import Job
from engine.models.rollup import Gap, GapReport

STALE_PENALTY = Decimal("0.5")
DEGRADED_PREFIXES = ("cache:", "fallback:")


def assess(job: Job, today: date) -> GapReport:
    gaps: list[Gap] = []
    resolved = 0
    total = 0
    stale = 0
    degraded = False
    window = job.settings.staleness_days

    for item in job.work_items:
        if not item.valid:
            gaps.append(Gap(
                kind="invalid_item", where=item.name,
                detail=item.error or "work item is invalid and excluded from the roll-up",
            ))
            continue

        for line in list(item.material_lines) + list(item.labor_lines):
            ref = getattr(line, "unit_cost", None) or getattr(line, "base_wage")
            total += 1
            if ref.source.startswith(DEGRADED_PREFIXES):
                degraded = True
            if ref.included:
                resolved += 1
                if ref.is_stale(today, window):
                    stale += 1
                    gaps.append(Gap(
                        kind="stale", where=f"{item.name}",
                        detail=(
                            f"{ref.source} priced {ref.as_of.isoformat()}, "
                            f"older than {window} days"
                        ),
                    ))
            elif ref.confidence == "seed":
                gaps.append(Gap(
                    kind="seed", where=item.name,
                    detail=f"{ref.rule} - excluded from the total",
                ))
            else:
                gaps.append(Gap(
                    kind="unresolved", where=item.name,
                    detail=f"{ref.rule} - excluded from the total",
                ))

    s = job.settings
    if s.overhead_method == "per_labor_hour":
        for field in ("annual_overhead", "annual_billable_hours"):
            if getattr(s, field) is None:
                gaps.append(Gap(
                    kind="setting", where="settings",
                    detail=f"{field} is not configured; the job cannot be priced",
                ))
    elif s.overhead_pct is None:
        gaps.append(Gap(
            kind="setting", where="settings",
            detail="overhead_pct is not configured; the job cannot be priced",
        ))

    if total == 0:
        score = Decimal("0.00")
    else:
        raw = (Decimal(resolved) - STALE_PENALTY * Decimal(stale)) / Decimal(total)
        score = max(Decimal(0), raw).quantize(Decimal("0.01"))
    if any(g.kind == "setting" for g in gaps):
        score = (score * Decimal("0.5")).quantize(Decimal("0.01"))

    return GapReport(
        gaps=gaps, resolved_lines=resolved, total_lines=total,
        stale_lines=stale, score=score, degraded=degraded,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_quality.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add engine/quality.py engine/models/rollup.py tests/test_quality.py
git commit -m "feat: add gap report, staleness flags, and computed quality score"
```

---

### Task 11: BLS labor provider with recorded fixtures

**Files:**
- Create: `engine/providers/bls_labor.py`, `data/zip_cbsa.csv`, `tests/fixtures/bls_oews_47-2031.json`
- Test: `tests/test_bls_labor.py`

**Interfaces:**
- Consumes: `PriceRef`, `PriceContext`.
- Produces:
  - `BlsLaborProvider(fetch: Callable[[str], dict], crosswalk: dict[str, str], api_key: str | None = None)`
  - `BlsLaborProvider.series_id(cbsa: str, soc: str) -> str`
  - `resolve_metro(zip_code: str, crosswalk: dict[str, str]) -> str | None`
  - `load_crosswalk(path) -> dict[str, str]`
  - `http_fetch(series_id, api_key) -> dict` (the only network-touching function)

**Background the implementer needs:** BLS publishes OEWS wages through the Public Data API v2 as time series. The series ID is built from an area code and an occupation code, and datatype `13` is the mean hourly wage. Series IDs are constructed, not searched. The default suite must never hit the network — `fetch` is injected so tests pass a fixture reader.

- [ ] **Step 1: Write the failing test**

`tests/fixtures/bls_oews_47-2031.json` — a trimmed but structurally faithful BLS API response:

```json
{
  "status": "REQUEST_SUCCEEDED",
  "Results": {
    "series": [
      {
        "seriesID": "OEUM003890000000047203113",
        "data": [
          {"year": "2026", "period": "A01", "value": "32.14", "footnotes": [{}]}
        ]
      }
    ]
  }
}
```

`tests/test_bls_labor.py`:

```python
import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.providers.bls_labor import BlsLaborProvider, resolve_metro

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_days=90)


def _fetch(series_id: str) -> dict:
    return json.loads((FIXTURES / "bls_oews_47-2031.json").read_text(encoding="utf-8"))


def test_series_id_is_constructed_from_cbsa_and_soc():
    assert BlsLaborProvider.series_id("0038900", "47-2031") == "OEUM003890000000047203113"


def test_wage_resolves_with_full_provenance():
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={"97201": "0038900"})
    ref = provider.labor("47-2031", CTX)
    assert ref.value == Decimal("32.14")
    assert ref.unit == "hr"
    assert ref.confidence == "confirmed"
    assert ref.source == "bls:oews:47-2031:0038900"
    assert "OEWS" in ref.rule


def test_returns_none_when_metro_unknown_so_chain_continues():
    ctx = PriceContext(site_zip="00000", metro=None, as_of=date(2026, 8, 9), staleness_days=90)
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={})
    assert provider.labor("47-2031", ctx) is None


def test_returns_none_on_api_error_so_chain_can_fall_back():
    def failing(series_id):
        return {"status": "REQUEST_NOT_PROCESSED", "Results": {}}

    provider = BlsLaborProvider(fetch=failing, crosswalk={"97201": "0038900"})
    assert provider.labor("47-2031", CTX) is None


def test_provides_no_materials():
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={"97201": "0038900"})
    assert provider.material("2X4-STUD", CTX) is None


def test_resolve_metro_uses_crosswalk():
    assert resolve_metro("97201", {"97201": "0038900"}) == "0038900"
    assert resolve_metro("00000", {"97201": "0038900"}) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_bls_labor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.providers.bls_labor'`

- [ ] **Step 3: Write minimal implementation**

`engine/providers/bls_labor.py`:

```python
"""BLS OEWS wage provider.

Series IDs are constructed, not searched:
    OE  U  M  <7-digit area>  000000  <6-digit SOC, no hyphen>  13
                                                                ^^ mean hourly wage

The `fetch` callable is injected so the default test suite never touches the
network. `http_fetch` is the only function here that makes a request.
"""
from __future__ import annotations

import csv
import pathlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

from engine.models.price import PriceContext, PriceRef

BLS_ENDPOINT = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
MEAN_HOURLY_WAGE = "13"
TIMEOUT_SECONDS = 10.0


def load_crosswalk(path: pathlib.Path) -> dict[str, str]:
    """Load a ZIP -> CBSA crosswalk. Columns: zip,cbsa."""
    crosswalk: dict[str, str] = {}
    with pathlib.Path(path).open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            zip_code = (row.get("zip") or "").strip()
            cbsa = (row.get("cbsa") or "").strip()
            if zip_code and cbsa:
                crosswalk[zip_code] = cbsa
    return crosswalk


def resolve_metro(zip_code: str, crosswalk: dict[str, str]) -> str | None:
    return crosswalk.get(zip_code.strip())


def http_fetch(series_id: str, api_key: str | None = None) -> dict:
    payload: dict = {"seriesid": [series_id]}
    if api_key:
        payload["registrationkey"] = api_key
    response = httpx.post(BLS_ENDPOINT, json=payload, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


class BlsLaborProvider:
    name = "bls"

    def __init__(
        self,
        fetch: Callable[[str], dict],
        crosswalk: dict[str, str],
        api_key: str | None = None,
    ) -> None:
        self._fetch = fetch
        self.crosswalk = crosswalk
        self.api_key = api_key

    @staticmethod
    def series_id(cbsa: str, soc: str) -> str:
        area = cbsa.zfill(7)
        occupation = soc.replace("-", "").zfill(6)
        return f"OEUM{area}000000{occupation}{MEAN_HOURLY_WAGE}"

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        return None

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        cbsa = ctx.metro or resolve_metro(ctx.site_zip, self.crosswalk)
        if not cbsa:
            return None
        try:
            payload = self._fetch(self.series_id(cbsa, soc))
        except Exception:
            return None
        if payload.get("status") != "REQUEST_SUCCEEDED":
            return None
        try:
            entry = payload["Results"]["series"][0]["data"][0]
            value = Decimal(entry["value"])
            year = int(entry["year"])
        except (KeyError, IndexError, ValueError, InvalidOperation):
            return None

        return PriceRef(
            value=value,
            unit="hr",
            source=f"bls:oews:{soc}:{cbsa}",
            as_of=date(year, 5, 1),
            confidence="confirmed",
            rule=(
                f"BLS OEWS mean hourly wage for SOC {soc} in area {cbsa}, "
                f"reference year {year}"
            ),
        )
```

`data/zip_cbsa.csv` — starter rows. The full crosswalk is published by HUD (ZIP–CBSA); document that in a header comment and let the user extend it. Unlisted ZIPs resolve to `None` and the user selects a metro manually, per spec §10.

```csv
zip,cbsa
97201,0038900
97202,0038900
97203,0038900
98101,0042660
94102,0041860
90012,0031080
10001,0035620
60601,0016980
77002,0026420
33101,0033100
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_bls_labor.py -v`
Expected: 6 passed

- [ ] **Step 5: Add a network-marked live check**

Append to `tests/test_bls_labor.py`:

```python
import pytest

from engine.providers.bls_labor import http_fetch


@pytest.mark.network
def test_live_bls_endpoint_returns_a_wage():
    """Excluded by default. Run with: pytest -m network"""
    payload = http_fetch(BlsLaborProvider.series_id("0038900", "47-2031"))
    assert payload["status"] == "REQUEST_SUCCEEDED"
```

Confirm it is excluded by default: `pytest tests/test_bls_labor.py -v` still reports 6 passed, 1 deselected when run with `-m "not network"`. Add `-m "not network"` to `addopts` in `pyproject.toml`.

- [ ] **Step 6: Commit**

```bash
git add engine/providers/bls_labor.py data/zip_cbsa.csv tests/test_bls_labor.py tests/fixtures/bls_oews_47-2031.json pyproject.toml
git commit -m "feat: add BLS OEWS labor provider with offline fixtures"
```

---

### Task 12: PPI escalation and the 1build stub

**Files:**
- Create: `engine/providers/bls_ppi.py`, `engine/providers/onebuild.py`, `tests/fixtures/bls_ppi_WPU081.json`
- Test: `tests/test_bls_ppi.py`, `tests/test_onebuild.py`

**Interfaces:**
- Consumes: `LocalBookProvider`, `PriceRef`.
- Produces:
  - `BlsPpiEscalator(book: LocalBookProvider, fetch, series_for_sku: dict[str, str])` — wraps a book provider and returns `confidence="escalated"` refs
  - `OneBuildProvider(api_key: str | None = None)` — returns `None` from both methods when no key is configured

- [ ] **Step 1: Write the failing test**

`tests/fixtures/bls_ppi_WPU081.json`:

```json
{
  "status": "REQUEST_SUCCEEDED",
  "Results": {
    "series": [
      {
        "seriesID": "WPU081",
        "data": [
          {"year": "2026", "period": "M07", "value": "220.0"},
          {"year": "2026", "period": "M01", "value": "200.0"}
        ]
      }
    ]
  }
}
```

`tests/test_bls_ppi.py`:

```python
import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.providers.bls_ppi import BlsPpiEscalator
from engine.providers.local_book import LocalBookProvider

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_days=90)


def _fetch(series_id: str) -> dict:
    return json.loads((FIXTURES / "bls_ppi_WPU081.json").read_text(encoding="utf-8"))


def _escalator():
    return BlsPpiEscalator(
        book=LocalBookProvider.from_csv(FIXTURES / "price_book.csv"),
        fetch=_fetch,
        series_for_sku={"DW-12": "WPU081"},
    )


def test_escalates_book_cost_by_index_ratio():
    ref = _escalator().material("DW-12", CTX)
    # book cost 16.95 quoted 2026-01 (index 200.0), latest index 220.0 -> x1.10
    assert ref.value == Decimal("18.65")
    assert ref.confidence == "escalated"
    assert "WPU081" in ref.source


def test_escalated_price_is_included_in_math():
    assert _escalator().material("DW-12", CTX).included is True


def test_sku_without_a_series_is_not_escalated():
    assert _escalator().material("2X4-STUD", CTX) is None


def test_seed_row_is_never_escalated():
    escalator = BlsPpiEscalator(
        book=LocalBookProvider.from_csv(FIXTURES / "price_book.csv"),
        fetch=_fetch, series_for_sku={"CONC-B": "WPU081"},
    )
    assert escalator.material("CONC-B", CTX) is None
```

`tests/test_onebuild.py`:

```python
from datetime import date

from engine.models.price import PriceContext
from engine.providers.onebuild import OneBuildProvider

CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_days=90)


def test_stub_returns_none_without_a_key_so_the_chain_falls_through():
    provider = OneBuildProvider()
    assert provider.material("2X4-STUD", CTX) is None
    assert provider.labor("47-2031", CTX) is None


def test_stub_satisfies_the_provider_protocol():
    from engine.providers.base import PriceProvider

    assert isinstance(OneBuildProvider(), PriceProvider)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_bls_ppi.py tests/test_onebuild.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.providers.bls_ppi'`

- [ ] **Step 3: Write minimal implementation**

`engine/providers/bls_ppi.py`:

```python
"""Escalate book costs by a BLS Producer Price Index series.

Escalation is honest but lossy, so the resulting PriceRef carries
confidence="escalated" and names both the series and the original quote date.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation

from engine.models.price import PriceContext, PriceRef
from engine.providers.local_book import LocalBookProvider

CENTS = Decimal("0.01")


class BlsPpiEscalator:
    name = "ppi"

    def __init__(
        self,
        book: LocalBookProvider,
        fetch: Callable[[str], dict],
        series_for_sku: dict[str, str],
    ) -> None:
        self.book = book
        self._fetch = fetch
        self.series_for_sku = series_for_sku

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        series = self.series_for_sku.get(sku)
        if series is None:
            return None
        row = self.book.rows.get(sku)
        if row is None or row.cost is None or row.quoted_on is None:
            return None

        indices = self._indices(series)
        if not indices:
            return None

        latest_key = max(indices)
        quoted_key = (row.quoted_on.year, row.quoted_on.month)
        base = indices.get(quoted_key) or indices.get(min(indices))
        latest = indices[latest_key]
        if not base or base == 0:
            return None

        escalated = (row.cost * latest / base).quantize(CENTS)
        return PriceRef(
            value=escalated,
            unit=row.unit,
            source=f"bls:ppi:{series}:escalated-from:{row.quoted_on.isoformat()}",
            as_of=ctx.as_of,
            confidence="escalated",
            rule=(
                f"book cost {row.cost} quoted {row.quoted_on.isoformat()} "
                f"escalated by PPI {series} ({base} -> {latest})"
            ),
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        return None

    def _indices(self, series: str) -> dict[tuple[int, int], Decimal]:
        try:
            payload = self._fetch(series)
        except Exception:
            return {}
        if payload.get("status") != "REQUEST_SUCCEEDED":
            return {}
        out: dict[tuple[int, int], Decimal] = {}
        try:
            for entry in payload["Results"]["series"][0]["data"]:
                period = entry["period"]
                if not period.startswith("M") or period == "M13":
                    continue
                out[(int(entry["year"]), int(period[1:]))] = Decimal(entry["value"])
        except (KeyError, IndexError, ValueError, InvalidOperation):
            return {}
        return out
```

`engine/providers/onebuild.py`:

```python
"""1build provider stub.

Implements the PriceProvider interface and returns None until an API key is
configured, so it can sit at the head of the chain without changing behaviour.
Wiring the GraphQL client is sub-project 5.
"""
from __future__ import annotations

from engine.models.price import PriceContext, PriceRef


class OneBuildProvider:
    name = "1build"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        if not self.configured:
            return None
        raise NotImplementedError("1build client lands in sub-project 5")

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        if not self.configured:
            return None
        raise NotImplementedError("1build client lands in sub-project 5")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_bls_ppi.py tests/test_onebuild.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add engine/providers/bls_ppi.py engine/providers/onebuild.py tests/test_bls_ppi.py tests/test_onebuild.py tests/fixtures/bls_ppi_WPU081.json
git commit -m "feat: add PPI escalation provider and 1build stub"
```

---

### Task 13: Ship the trade packs with golden fixtures

**Files:**
- Create: 13 YAML files under `data/assemblies/{framing,drywall,concrete,generic}/`
- Test: `tests/test_golden_assemblies.py`, `tests/fixtures/golden_price_book.csv`

**Interfaces:**
- Consumes: `load_all`, `takeoff`, `price_materials`, `price_labor`, `rollup`.
- Produces: `data/assemblies/` as the canonical pack directory, loadable by `load_all`.

**Assemblies to author.** Every one needs `steps`, and every `sku` must exist in `data/price_book.template.csv`.

| Trade | File | id | Key inputs |
|---|---|---|---|
| framing | `wall_interior.yaml` | `framing.wall.interior` | length_ft, height_ft, spacing_in |
| framing | `wall_exterior.yaml` | `framing.wall.exterior` | length_ft, height_ft, spacing_in |
| framing | `floor_joists.yaml` | `framing.floor.joists` | span_ft, width_ft, spacing_in |
| framing | `header.yaml` | `framing.header` | opening_ft, count |
| drywall | `hang_finish.yaml` | `drywall.hang_finish` | wall_sf, ceiling_sf |
| drywall | `tape_mud.yaml` | `drywall.tape_mud` | sheet_count |
| drywall | `paint_walls.yaml` | `paint.walls` | wall_sf, coats |
| drywall | `paint_ceilings.yaml` | `paint.ceilings` | ceiling_sf, coats |
| concrete | `slab_on_grade.yaml` | `concrete.slab` | length_ft, width_ft, thickness_in |
| concrete | `footing.yaml` | `concrete.footing` | length_ft, width_in, depth_in |
| concrete | `flatwork.yaml` | `concrete.flatwork` | area_sf, thickness_in |
| concrete | `pier.yaml` | `concrete.pier` | diameter_in, depth_ft, count |
| generic | `unit_item.yaml` | `generic.unit_item` | qty, hours_per_unit |

Worked example for the concrete slab, which exercises `rounding: quarter`:

```yaml
id: concrete.slab
trade: concrete
name: Slab on grade
version: 1
unit: slab
inputs:
  - {key: length_ft,    label: Length,    unit: ft, type: number, min: 0}
  - {key: width_ft,     label: Width,     unit: ft, type: number, min: 0}
  - {key: thickness_in, label: Thickness, unit: in, type: choice, choices: [4, 5, 6], default: 4}
materials:
  - {sku: CONC-3000,   qty: "length_ft * width_ft * thickness_in / 12 / 27", waste_pct: 8, rounding: quarter}
  - {sku: VAPOR-6,     qty: "length_ft * width_ft",                          waste_pct: 10, rounding: up}
  - {sku: GRAVEL-BASE, qty: "length_ft * width_ft * 4 / 12 / 27",            waste_pct: 10, rounding: quarter}
  - {sku: REBAR-4,     qty: "ceil(length_ft / 2) + ceil(width_ft / 2)",      waste_pct: 5,  rounding: up}
labor:
  - {trade: cement mason, soc: "47-2051", productivity_hr_per: 0.035, quantity: "length_ft * width_ft"}
steps:
  - "Confirm layout, string lines, and finished elevation against the site plan."
  - "Excavate and compact 4 in of base rock; verify compaction before proceeding."
  - "Lay 6 mil vapor barrier, lapping seams 6 in and taping."
  - "Set #4 rebar at 24 in on centre on chairs; tie intersections."
  - "Place concrete, screed to grade, and bull float before bleed water appears."
  - "Edge, cut control joints at 10 ft intervals, and finish to the specified texture."
  - "Cure for 7 days; protect from rain and freezing."
```

The `generic.unit_item` escape hatch:

```yaml
id: generic.unit_item
trade: generic
name: Generic unit item
version: 1
unit: item
inputs:
  - {key: qty,            label: Quantity,       type: number, min: 0}
  - {key: hours_per_unit, label: Hours per unit, unit: hr, type: number, default: 0}
materials:
  - {sku: GENERIC-UNIT, qty: "qty", waste_pct: 0, rounding: none}
labor:
  - {trade: general, soc: "47-2061", productivity_hr_per: 1, quantity: "qty * hours_per_unit"}
steps:
  - "Describe the scope of this item in the work item name."
```

Add `GENERIC-UNIT,User defined item,ea,,,,seed` to `data/price_book.template.csv`.

- [ ] **Step 1: Write the failing test**

`tests/fixtures/golden_price_book.csv` — fixed costs so goldens never move:

```csv
sku,item,unit,cost,supplier,quoted_on,confidence
2X4-STUD,2x4x8 SPF stud,ea,4.00,Golden,2026-08-01,confirmed
2X4-PLATE,2x4 SPF plate,lf,1.00,Golden,2026-08-01,confirmed
CONC-3000,Ready mix 3000 psi,cy,180.00,Golden,2026-08-01,confirmed
VAPOR-6,6 mil vapor barrier,sf,0.20,Golden,2026-08-01,confirmed
GRAVEL-BASE,Crushed base rock,cy,45.00,Golden,2026-08-01,confirmed
REBAR-4,#4 rebar 20 ft,ea,12.00,Golden,2026-08-01,confirmed
```

`tests/test_golden_assemblies.py`:

```python
import pathlib
from datetime import date
from decimal import Decimal

import pytest

from engine.models.price import PriceContext
from engine.packs import load_all
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.takeoff import takeoff

ASSEMBLIES = pathlib.Path(__file__).parent.parent / "data" / "assemblies"
GOLDEN_BOOK = pathlib.Path(__file__).parent / "fixtures" / "golden_price_book.csv"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_days=3650)


@pytest.fixture(scope="module")
def packs():
    return load_all(ASSEMBLIES)


def test_every_pack_loads_and_validates(packs):
    assert len(packs) == 13


def test_every_pack_has_steps(packs):
    missing = [pid for pid, a in packs.items() if not a.steps]
    assert missing == []


def test_every_referenced_sku_exists_in_the_template_book(packs):
    template = pathlib.Path(__file__).parent.parent / "data" / "price_book.template.csv"
    known = set(LocalBookProvider.from_csv(template).rows)
    unknown = {
        (pid, m.sku) for pid, a in packs.items() for m in a.materials if m.sku not in known
    }
    assert unknown == set()


def test_golden_interior_wall(packs):
    """20ft x 9ft wall at 16in OC. Hand-verified once, then locked."""
    result = takeoff(packs["framing.wall.interior"],
                     {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_net == Decimal("16")
    assert studs.qty_with_waste == Decimal("18")

    chain = ProviderChain([LocalBookProvider.from_csv(GOLDEN_BOOK)])
    lines = price_materials(result.materials, chain, CTX)
    assert next(ln for ln in lines if ln.sku == "2X4-STUD").extended == Decimal("72.00")
    assert result.labor[0].hours == Decimal("8.100")


def test_golden_slab_on_grade(packs):
    """10ft x 20ft slab at 4in. Concrete rounds to the quarter yard."""
    result = takeoff(packs["concrete.slab"],
                     {"length_ft": 10, "width_ft": 20, "thickness_in": 4})
    conc = next(m for m in result.materials if m.sku == "CONC-3000")
    # 10*20*4/12/27 = 2.4691 cy; +8% = 2.6667; rounded up to the quarter = 2.75
    assert conc.qty_with_waste == Decimal("2.75")

    chain = ProviderChain([LocalBookProvider.from_csv(GOLDEN_BOOK)])
    lines = price_materials(result.materials, chain, CTX)
    assert next(ln for ln in lines if ln.sku == "CONC-3000").extended == Decimal("495.00")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_golden_assemblies.py -v`
Expected: FAIL — `data/assemblies` does not exist

- [ ] **Step 3: Author the 13 packs**

Write each YAML file per the table above, following the `concrete.slab` and `generic.unit_item` shapes. Every pack must declare `id, trade, name, version, unit, inputs, materials, labor, steps`. Every declared input must appear in at least one formula — `_validate` rejects unused inputs. Steps are real trade sequence, not filler: a crew lead must be able to follow them.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_golden_assemblies.py -v`
Expected: 5 passed

If `test_golden_interior_wall` fails on the stud count, verify the formula is `ceil(length_ft * 12 / spacing_in) + 1` — 20 ft at 16 in OC is 15 bays plus 1, then +10% waste rounds 17.6 up to 18.

- [ ] **Step 5: Commit**

```bash
git add data/assemblies data/price_book.template.csv tests/test_golden_assemblies.py tests/fixtures/golden_price_book.csv
git commit -m "feat: ship framing, drywall, concrete, and generic assembly packs with goldens"
```

---

### Task 14: The CLI — validate packs and produce a bid

**Files:**
- Create: `cli/validate_packs.py`, `cli/estimate.py`, `engine/assemble.py`, `examples/job_kitchen.json`
- Test: `tests/test_assemble.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `build_job(spec: dict, packs, chain, burden_for_soc, ctx) -> Job` in `engine/assemble.py` — the composition root that turns a job spec into a fully priced `Job`, catching `TakeoffError` per work item and marking that item `valid=False` with the failing expression
  - `python -m cli.validate_packs [--dir data/assemblies]` → exit 0 or 1
  - `python -m cli.estimate <job.json>` → bid table, gap report, lineage table

- [ ] **Step 1: Write the failing test**

`examples/job_kitchen.json`:

```json
{
  "name": "Kitchen remodel - Smith",
  "client": "Smith",
  "site_zip": "97201",
  "settings": {
    "overhead_method": "per_labor_hour",
    "annual_overhead": "60000",
    "annual_billable_hours": "1500",
    "contingency_pct": "0.05",
    "target_margin_pct": "0.25",
    "material_tax_rate": "0",
    "labor_taxable": false,
    "staleness_days": 90
  },
  "burden": {
    "fica": "0.0765", "futa_suta": "0.019", "workers_comp": "0.12",
    "general_liability": "0.024", "benefits": "0.05"
  },
  "work_items": [
    {"name": "North wall", "assembly_id": "framing.wall.interior",
     "inputs": {"length_ft": 20, "height_ft": 9, "spacing_in": 16}},
    {"name": "Slab patch", "assembly_id": "concrete.slab",
     "inputs": {"length_ft": 10, "width_ft": 20, "thickness_in": 4}}
  ]
}
```

`tests/test_assemble.py`:

```python
import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.assemble import build_job
from engine.models.price import BurdenStack, PriceContext
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup

ROOT = pathlib.Path(__file__).parent.parent
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_days=3650)


def _build(spec_overrides=None):
    spec = json.loads((ROOT / "examples" / "job_kitchen.json").read_text(encoding="utf-8"))
    if spec_overrides:
        spec.update(spec_overrides)
    packs = load_all(ROOT / "data" / "assemblies")
    chain = ProviderChain([
        LocalBookProvider.from_csv(pathlib.Path(__file__).parent / "fixtures" / "golden_price_book.csv")
    ])
    burden = BurdenStack.flat(**spec["burden"], as_of=date(2026, 8, 1))
    return build_job(spec, packs, chain, lambda soc: burden, CTX)


def test_builds_a_job_with_both_work_items():
    job = _build()
    assert len(job.work_items) == 2
    assert all(item.pack_hash for item in job.work_items)


def test_invalid_inputs_mark_the_item_not_the_job():
    job = _build({"work_items": [
        {"name": "Bad wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20, "spacing_in": 18}},
    ]})
    assert job.work_items[0].valid is False
    assert "spacing_in" in job.work_items[0].error


def test_invalid_item_is_excluded_from_the_rollup_and_named_as_a_gap():
    job = _build({"work_items": [
        {"name": "Good wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20}},
        {"name": "Bad wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20, "spacing_in": 18}},
    ]})
    report = assess(job, date(2026, 8, 9))
    assert any(g.kind == "invalid_item" for g in report.gaps)
    assert rollup(job).direct_cost > Decimal("0")
```

`tests/test_cli.py`:

```python
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).parent.parent


def test_validate_packs_exits_zero_on_the_shipped_packs():
    result = subprocess.run(
        [sys.executable, "-m", "cli.validate_packs"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "13 assemblies" in result.stdout


def test_estimate_prints_a_bid_with_lineage():
    result = subprocess.run(
        [sys.executable, "-m", "cli.estimate", "examples/job_kitchen.json",
         "--book", "tests/fixtures/golden_price_book.csv"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DIRECT COST" in result.stdout
    assert "LINEAGE" in result.stdout
    assert "equivalent markup" in result.stdout


def test_estimate_without_overhead_settings_prints_cost_only(tmp_path):
    import json

    spec = json.loads((ROOT / "examples" / "job_kitchen.json").read_text(encoding="utf-8"))
    spec["settings"]["annual_overhead"] = None
    path = tmp_path / "no_overhead.json"
    path.write_text(json.dumps(spec), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "cli.estimate", str(path),
         "--book", "tests/fixtures/golden_price_book.csv"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert "COST ONLY" in result.stdout
    assert "PRICE" not in result.stdout
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_assemble.py tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.assemble'`

- [ ] **Step 3: Write minimal implementation**

`engine/assemble.py`:

```python
"""Composition root: a job spec becomes a fully priced Job.

A work item whose inputs fail validation is marked invalid and excluded from
the roll-up. One bad measurement never invalidates the whole bid.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from engine.labor import price_labor
from engine.models.assembly import Assembly
from engine.models.job import Job, JobSettings, WorkItem
from engine.models.price import BurdenStack, PriceContext
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.takeoff import TakeoffError, takeoff


def build_job(
    spec: dict,
    packs: dict[str, Assembly],
    chain: ProviderChain,
    burden_for_soc: Callable[[str], BurdenStack],
    ctx: PriceContext,
) -> Job:
    settings = JobSettings(
        overhead_method=spec["settings"].get("overhead_method", "per_labor_hour"),
        annual_overhead=_dec(spec["settings"].get("annual_overhead")),
        annual_billable_hours=_dec(spec["settings"].get("annual_billable_hours")),
        overhead_pct=_dec(spec["settings"].get("overhead_pct")),
        contingency_pct=_dec(spec["settings"]["contingency_pct"]),
        target_margin_pct=_dec(spec["settings"]["target_margin_pct"]),
        material_tax_rate=_dec(spec["settings"]["material_tax_rate"]),
        labor_taxable=bool(spec["settings"]["labor_taxable"]),
        staleness_days=int(spec["settings"].get("staleness_days", 90)),
    )

    items: list[WorkItem] = []
    for raw in spec["work_items"]:
        assembly = packs.get(raw["assembly_id"])
        if assembly is None:
            items.append(_invalid(raw, "", f"unknown assembly {raw['assembly_id']!r}"))
            continue
        try:
            result = takeoff(assembly, raw.get("inputs", {}), _dec(raw.get("waste_pct_override")))
        except TakeoffError as exc:
            items.append(_invalid(raw, assembly.pack_hash, str(exc)))
            continue

        items.append(WorkItem(
            id=uuid.uuid4(),
            assembly_id=assembly.id,
            pack_hash=assembly.pack_hash,
            name=raw.get("name", assembly.name),
            inputs={k: _dec(v) if _is_num(v) else v for k, v in raw.get("inputs", {}).items()},
            waste_pct_override=_dec(raw.get("waste_pct_override")),
            material_lines=price_materials(result.materials, chain, ctx),
            labor_lines=price_labor(result.labor, chain, burden_for_soc, ctx),
            valid=True, error=None,
        ))

    return Job(
        id=uuid.uuid4(), name=spec["name"], client=spec.get("client"),
        site_zip=spec["site_zip"], status="draft",
        created_at=datetime.now(), bid_date=None,
        work_items=items, settings=settings, revision=1,
    )


def _invalid(raw: dict, pack_hash: str, error: str) -> WorkItem:
    return WorkItem(
        id=uuid.uuid4(), assembly_id=raw.get("assembly_id", "?"), pack_hash=pack_hash,
        name=raw.get("name", "?"), inputs={}, waste_pct_override=None,
        material_lines=[], labor_lines=[], valid=False, error=error,
    )


def _dec(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _is_num(value) -> bool:
    try:
        Decimal(str(value))
        return True
    except Exception:
        return False
```

`cli/validate_packs.py`:

```python
"""Validate every assembly pack. Exit 1 on the first failure."""
from __future__ import annotations

import argparse
import pathlib
import sys

from engine.packs import PackError, load_all


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate assembly packs")
    parser.add_argument("--dir", default="data/assemblies")
    args = parser.parse_args()

    try:
        packs = load_all(pathlib.Path(args.dir))
    except PackError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print(f"OK: {len(packs)} assemblies validated in {args.dir}")
    for pid in sorted(packs):
        a = packs[pid]
        print(f"  {pid:<28} {a.trade:<10} {len(a.materials)} materials  {len(a.steps)} steps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`cli/estimate.py`:

```python
"""Price a job spec and print the bid, the gaps, and the lineage."""
from __future__ import annotations

import argparse
import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.assemble import build_job
from engine.models.price import BurdenStack, PriceContext
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup

RULE = "-" * 78


def _money(v: Decimal | None) -> str:
    return "     --" if v is None else f"{v:>10,.2f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Produce a bid from a job spec")
    parser.add_argument("job")
    parser.add_argument("--packs", default="data/assemblies")
    parser.add_argument("--book", default="data/price_book.template.csv")
    args = parser.parse_args()

    spec = json.loads(pathlib.Path(args.job).read_text(encoding="utf-8"))
    packs = load_all(pathlib.Path(args.packs))
    chain = ProviderChain([LocalBookProvider.from_csv(pathlib.Path(args.book))])
    burden = BurdenStack.flat(**spec["burden"], as_of=date.today())
    ctx = PriceContext(
        site_zip=spec["site_zip"], metro=None, as_of=date.today(),
        staleness_days=int(spec["settings"].get("staleness_days", 90)),
    )

    job = build_job(spec, packs, chain, lambda soc: burden, ctx)
    r = rollup(job)
    report = assess(job, ctx.as_of)

    print(f"\n{job.name}   ({job.site_zip})\n{RULE}")
    for item in job.work_items:
        flag = "" if item.valid else "  [EXCLUDED - INVALID]"
        print(f"{item.name}{flag}")
        if not item.valid:
            print(f"    {item.error}")
            continue
        for line in item.material_lines:
            mark = " " if line.extended is not None else "!"
            print(f"  {mark} {line.sku:<14}{line.qty:>9} {line.unit:<7}{_money(line.extended)}")
        for line in item.labor_lines:
            mark = " " if line.extended is not None else "!"
            print(f"  {mark} {line.trade:<14}{line.hours:>9} hr     {_money(line.extended)}")

    print(RULE)
    print(f"{'MATERIALS':<24}{_money(r.material_cost)}")
    print(f"{'LABOR':<24}{_money(r.labor_cost)}")
    print(f"{'DIRECT COST':<24}{_money(r.direct_cost)}")
    if r.cost_only:
        print(f"\n*** {r.cost_only_reason} ***")
    else:
        print(f"{'OVERHEAD':<24}{_money(r.overhead)}   "
              f"({r.total_labor_hours} hr x {r.overhead_rate:.2f}/hr)")
        print(f"{'CONTINGENCY':<24}{_money(r.contingency)}")
        print(f"{'BREAK EVEN':<24}{_money(r.break_even)}")
        print(f"{'PRICE':<24}{_money(r.price)}   "
              f"margin {r.margin_pct:.1%} - equivalent markup "
              f"{r.equivalent_markup_pct:.1%}")
        print(f"{'TAX':<24}{_money(r.tax)}")
        print(f"{'TOTAL':<24}{_money(r.total)}")

    print(f"\nDATA QUALITY  {report.score:.0%}   "
          f"{report.resolved_lines}/{report.total_lines} lines resolved"
          f"{'   [DEGRADED]' if report.degraded else ''}")
    if report.gaps:
        print("\nGAPS")
        for gap in report.gaps:
            print(f"  [{gap.kind}] {gap.where}: {gap.detail}")

    print(f"\nLINEAGE\n{RULE}")
    for item in job.work_items:
        for line in item.material_lines:
            ref = line.unit_cost
            print(f"  {line.sku:<14}{str(ref.value):<10}{ref.confidence:<12}"
                  f"{str(ref.as_of):<12}{ref.source}")
        for line in item.labor_lines:
            ref = line.base_wage
            print(f"  {line.trade:<14}{str(ref.value):<10}{ref.confidence:<12}"
                  f"{str(ref.as_of):<12}{ref.source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the full suite**

```bash
pytest -v
python -m cli.validate_packs
python -m cli.estimate examples/job_kitchen.json --book tests/fixtures/golden_price_book.csv
```
Expected: all tests pass; `validate_packs` prints `OK: 13 assemblies validated`; `estimate` prints a bid ending in a LINEAGE table.

- [ ] **Step 5: Verify the suite passes with no network**

Disconnect the network (or run `pytest -m "not network"`) and confirm the full suite still passes. This is acceptance criterion 10.

- [ ] **Step 6: Commit**

```bash
git add engine/assemble.py cli examples tests/test_assemble.py tests/test_cli.py
git commit -m "feat: add job assembly composition root and estimator CLI"
```

---

## Acceptance check for Plan 1

Run at the end. These map to spec §12; the remainder are Plan 2's.

| # | Spec criterion | Verified by |
|---|---|---|
| 1 | Priced bid from all four trade packs | `test_cli.py::test_estimate_prints_a_bid_with_lineage` |
| 2 | Every value traceable to source, date, confidence | LINEAGE table in `cli/estimate.py` |
| 3 | Live BLS labor rates, clean fallback with no network | `test_bls_labor.py` |
| 4 | Seed/unresolved excluded and named | `test_rollup.py::test_seed_line_does_not_change_the_total` |
| 5 | Blank overhead renders COST ONLY | `test_cli.py::test_estimate_without_overhead_settings_prints_cost_only` |
| 9 | Every assembly has a passing golden | `test_golden_assemblies.py` |
| 10 | Full suite passes with no network | Task 14 Step 5 |

Criteria 6 (bid reproducibility), 7 (reprice revisions), and 8 (no cost in the client proposal) require persistence and the web layer, and are Plan 2's acceptance gate.

---

## Self-review notes

Checked against the spec:

- **Spec coverage.** §3 architecture → Task 1. §4 model → Tasks 3, 7, 9. §5 economics → Tasks 8, 9. §6 packs → Tasks 2, 4, 13. §7 providers → Tasks 6, 11, 12. §8 persistence → **Plan 2**. §9 web surface → **Plan 2**. §10 failure behaviour → Tasks 6, 8, 9, 10, 14. §11 testing → every task.
- **Two spec gaps found and closed**, with back-ports scheduled inside Tasks 5 and 9 rather than left as follow-ups: material rounding after waste, and the margin ceiling.
- **Type consistency.** `PriceRef.included`, `BurdenStack.multiplier`, `MaterialQty.qty_with_waste`, `LaborQty.hours`, `MaterialLine.extended`, `Rollup.break_even`, and `GapReport.score` are named identically everywhere they appear.
- **§7 snapshot semantics** are partly deferred: Plan 1 freezes prices onto the in-memory `Job` at build time, which is the mechanism. Persisting that snapshot and diffing revisions is Plan 2, Task 1.
