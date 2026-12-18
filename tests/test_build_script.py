"""What `scripts/build_warehouse.sh` does when a step fails.

The script runs every step as `python -m <module>` under `set -euo pipefail`. These tests put a
stand-in `python` first on PATH that logs each module and fails the one named, then read which
modules ran. The point is the order of events, not any module's own work: export and publish must
never run after a weekly feed failed, because the export stamps a fresh `built_at` on whatever the
warehouse holds.
"""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_warehouse.sh"


def run_build(tmp_path: Path, failing_module: str | None) -> tuple[int, list[str], str]:
    shim_dir = tmp_path / "bin"
    shim_dir.mkdir()
    log = tmp_path / "ran.log"
    shim = shim_dir / "python"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$2" >> "{log}"\n'
        f'if [ "$2" = "{failing_module}" ]; then echo "{failing_module} failed" >&2; exit 1; fi\n'
    )
    shim.chmod(0o755)
    env = {**os.environ, "PATH": f"{shim_dir}:{os.environ['PATH']}"}
    result = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60
    )
    ran = log.read_text().split() if log.exists() else []
    return result.returncode, ran, result.stdout + result.stderr


# 1. The control: with nothing failing, the build reaches the coverage gate and then the export.
def test_a_clean_build_runs_the_coverage_gate_then_the_export(tmp_path):
    code, ran, _ = run_build(tmp_path, None)
    assert code == 0
    assert ran.index("src.export.gate") < ran.index("src.export.build")


# 2. A weekly feed (Sleeper projections live in src.silver.sleeper) stops the build before export.
def test_a_failed_weekly_feed_stops_the_build_before_the_export(tmp_path):
    code, ran, _ = run_build(tmp_path, "src.silver.sleeper")
    assert code != 0
    assert "src.export.build" not in ran
    assert "src.export.gate" not in ran


# 3. A coverage gate failure also stops it before export.
def test_a_failed_coverage_gate_stops_the_build_before_the_export(tmp_path):
    code, ran, _ = run_build(tmp_path, "src.export.gate")
    assert code != 0
    assert "src.export.build" not in ran


# 4. A load or model error still fails the build, wherever it happens.
@pytest.mark.parametrize("module", ["src.silver.espn", "src.gold.weekly_projections"])
def test_a_load_or_model_error_still_fails_the_build(tmp_path, module):
    code, ran, _ = run_build(tmp_path, module)
    assert code != 0
    assert "src.export.build" not in ran
