"""metriq-gym's own CLI, dispatching and scoring a benchmark through Qly.

Runs against the local fake Qly API (tests/fake_qly_api.py), so it spends
nothing and needs no key. Skipped unless metriq-gym is installed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("metriq_gym")

from .fake_qly_api import FakeQlyAPI

pytestmark = pytest.mark.e2e

SV1 = "aws:arn:aws:braket:::device/quantum-simulator/amazon/sv1"


def _mgym(args: list[str], env: dict[str, str], cwd: Path) -> str:
    mgym = shutil.which("mgym")
    assert mgym, "metriq-gym's mgym command is not on PATH"
    done = subprocess.run(
        [mgym, *args], check=False, env=env, cwd=cwd, capture_output=True, text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


# Both devices are noiseless simulators, so WIT should score close to 1. Clifft
# returns Qiskit-order counts and the Braket device returns them reversed; a
# score near 1 on both shows the reversal is undone.
@pytest.mark.parametrize("device", ["clifft:clifft-sim", SV1])
def test_wit_scores_near_one(device: str, tmp_path: Path) -> None:
    (tmp_path / "wit.json").write_text(
        json.dumps({"benchmark_name": "WIT", "num_qubits": 6, "shots": 1000})
    )
    with FakeQlyAPI() as api:
        env = {
            **os.environ,
            "QLY_API_KEY": "qly_test_key",
            "QLY_BASE_URL": api.url,
            "MGYM_LOCAL_DB_DIR": str(tmp_path / "db"),
        }
        out = _mgym(["job", "dispatch", "wit.json", "-p", "qly", "-d", device], env, tmp_path)
        assert "dispatched" in out, out
        _mgym(["job", "poll", "latest", "--json", "result.json"], env, tmp_path)

    result = json.loads((tmp_path / "result.json").read_text())
    assert result["platform"] == {
        "device": device,
        "device_metadata": result["platform"]["device_metadata"],
        "provider": "qly",
    }
    assert result["results"]["score"]["value"] > 0.95
    assert all(job["qasm"].startswith("OPENQASM 2.0;") for job in api.submitted)
