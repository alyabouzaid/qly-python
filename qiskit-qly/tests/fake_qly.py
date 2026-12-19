"""A stand-in for Qly's /api/v1, run on Qiskit's BasicSimulator.

It answers the way the real service does, including the part that matters most
here: each provider's own bit order, which Qly passes through unchanged.
Braket-style providers ("aws") key outcomes by measured qubit, lowest leftmost;
IBM-style ("ibm", "clifft") key them in Qiskit's order.
"""

from __future__ import annotations

import itertools
import json
import re
from typing import Any, Dict, List

import responses
from qiskit import qasm2, transpile
from qiskit.providers.basic_provider import BasicSimulator

BASE = "https://qly.test"

DEVICES: List[Dict[str, Any]] = [
    {"provider": "clifft", "id": "clifft-sim", "name": "Clifft Simulator", "qubits": 30, "type": "simulator", "status": "online", "price": "Free"},
    {"provider": "ibm", "id": "ibm_kingston", "name": "IBM Kingston", "qubits": 156, "type": "real", "status": "online", "shots_min": 1, "shots_max": 100000},
    {"provider": "aws", "id": "arn:aws:braket:::device/quantum-simulator/amazon/sv1", "name": "SV1 Simulator", "qubits": 34, "type": "simulator", "status": "online"},
    {"provider": "aws", "id": "arn:aws:braket:us-west-1::device/qpu/rigetti/Cepheus-1-108Q", "name": "Cepheus", "qubits": 108, "type": "real", "status": "online", "shots_min": 10, "shots_max": 50000},
    {"provider": "ionq", "id": "simulator", "name": "IonQ Simulator", "qubits": 29, "type": "simulator", "status": "online"},
    {"provider": "azure", "id": "ionq.simulator", "name": "IonQ Simulator (Azure)", "qubits": 29, "type": "simulator", "status": "online"},
    {"provider": "azure", "id": "microsoft.estimator", "name": "Azure Resource Estimator", "qubits": 0, "type": "simulator", "status": "online"},
    {"provider": "dwave", "id": "Advantage_system6.4", "name": "Advantage", "qubits": 5000, "type": "real", "status": "online"},
    {"provider": "aws", "id": "simulator", "name": "Name clash", "qubits": 10, "type": "simulator", "status": "online"},
]

QUBIT_ORDER = {"aws", "ionq", "rigetti"}


class FakeQly:
    def __init__(self, rsps: responses.RequestsMock, polls_before_done: int = 1) -> None:
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.submitted: List[Dict[str, Any]] = []
        self.fail_next = False
        self._ids = itertools.count(1)
        self._polls_before_done = polls_before_done
        self._sim = BasicSimulator()
        rsps.add(responses.GET, f"{BASE}/api/v1/devices", json={"devices": DEVICES})
        rsps.add_callback(responses.POST, f"{BASE}/api/v1/jobs", callback=self._submit)
        rsps.add_callback(responses.GET, re.compile(rf"{BASE}/api/v1/jobs/[^/?]+"), callback=self._get)
        rsps.add_callback(responses.POST, f"{BASE}/api/v1/estimate", callback=self._estimate)

    def _counts(self, qasm: str, shots: int, provider: str) -> Dict[str, int]:
        circ = qasm2.loads(qasm)
        res = self._sim.run(transpile(circ, self._sim), shots=shots, seed_simulator=11).result()
        counts = {k.replace(" ", ""): v for k, v in res.get_counts().items()}
        if provider not in QUBIT_ORDER:
            return counts
        # Braket: one character per measured qubit, ascending qubit, q0 leftmost.
        n = circ.num_clbits
        meas = sorted(
            (circ.find_bit(i.qubits[0]).index, circ.find_bit(i.clbits[0]).index)
            for i in circ.data
            if i.operation.name == "measure"
        )
        out: Dict[str, int] = {}
        for key, v in counts.items():
            k = "".join(key[n - 1 - c] for _q, c in meas)
            out[k] = out.get(k, 0) + v
        return out

    def _submit(self, request):
        body = json.loads(request.body)
        self.submitted.append(body)
        jid = f"job{next(self._ids)}"
        fail = self.fail_next
        self.fail_next = False
        self.jobs[jid] = {
            "body": body,
            "polls": 0,
            "fail": fail,
            "counts": None if fail else self._counts(body["qasm"], body["shots"], body["provider"]),
        }
        return 200, {}, json.dumps(
            {"id": jid, "provider": body["provider"], "device": body["device"], "status": "QUEUED",
             "shots": body["shots"], "primitive": "sampler"}
        )

    def _get(self, request):
        jid = request.url.rsplit("/", 1)[-1]
        job = self.jobs.get(jid)
        if job is None:
            return 404, {}, json.dumps({"error": "Job not found"})
        job["polls"] += 1
        body = job["body"]
        done = job["polls"] > self._polls_before_done
        status = ("FAILED" if job["fail"] else "COMPLETED") if done else "RUNNING"
        payload = {
            "id": jid, "provider": body["provider"], "device": body["device"], "status": status,
            "done": done, "shots": body["shots"], "qasm": body["qasm"],
            "results": {"counts": job["counts"]} if done and not job["fail"] else None,
            "error": "Device went offline" if done and job["fail"] else None,
            "cost_cents": 0, "created_at": "2026-12-19T00:00:00Z",
            "run_facts": {"shots": body["shots"], "native_gate_counts": {"cz": 1}} if done else {},
        }
        return 200, {}, json.dumps(payload)

    def _estimate(self, request):
        body = json.loads(request.body)
        return 200, {}, json.dumps(
            {"provider": body["provider"], "device": body["device"], "shots": body["shots"],
             "billing": "per_shot", "exact": True, "cost_cents": 35, "cost_formatted": "$0.35"}
        )
