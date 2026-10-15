import json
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
    assert "23 assemblies" in result.stdout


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
