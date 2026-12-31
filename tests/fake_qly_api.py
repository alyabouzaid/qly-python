"""A stand-in for Qly's /api/v1 device and job endpoints, for local tests.

It runs each submitted OpenQASM circuit on Qiskit Aer and returns counts the
way the real providers do: ``clifft`` in Qiskit order (q0 rightmost) and
``aws`` in Braket order (q0 leftmost). That lets a test check the provider's
bit-order handling as well as the request shapes. It is a test fixture, not a
model of Qly's pricing, limits or queueing.
"""

from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

DEVICES = [
    {"provider": "clifft", "id": "clifft-sim", "name": "Clifft Simulator", "qubits": 32,
     "type": "simulator", "status": "online", "price": "Free"},
    {"provider": "aws", "id": "arn:aws:braket:::device/quantum-simulator/amazon/sv1",
     "name": "SV1 Simulator", "qubits": 34, "type": "simulator", "status": "online"},
    {"provider": "quera", "id": "aquila", "name": "Aquila", "qubits": 256,
     "type": "real", "status": "online"},
]


def _run(qasm: str, shots: int, provider: str) -> dict[str, int]:
    from qiskit import qasm2, transpile
    from qiskit_aer import AerSimulator

    circuit = qasm2.loads(qasm)
    backend = AerSimulator()
    counts = backend.run(transpile(circuit, backend), shots=shots, seed_simulator=7).result()
    histogram: dict[str, int] = counts.get_counts()
    if provider == "aws":
        return {k[::-1]: v for k, v in histogram.items()}
    return histogram


class FakeQlyAPI:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.submitted: list[dict[str, Any]] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def _send(self, status: int, body: Any) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.headers.get("Authorization") != "Bearer qly_test_key":
                    return self._send(401, {"error": "Invalid API key"})
                path = self.path.split("?")[0]
                if path == "/api/v1/devices":
                    return self._send(200, {"devices": DEVICES})
                if path.startswith("/api/v1/jobs/"):
                    job = api.jobs.get(path.rsplit("/", 1)[1])
                    if job is None:
                        return self._send(404, {"error": "Job not found"})
                    return self._send(200, job)
                return self._send(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if self.headers.get("Authorization") != "Bearer qly_test_key":
                    return self._send(401, {"error": "Invalid API key"})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                api.submitted.append(body)
                job_id = uuid.uuid4().hex
                counts = _run(body["qasm"], body["shots"], body["provider"])
                api.jobs[job_id] = {
                    "id": job_id, "provider": body["provider"], "device": body["device"],
                    "status": "COMPLETED", "done": True, "shots": body["shots"],
                    "results": {"counts": counts}, "run_facts": {"execution_ms": 12.5},
                }
                return self._send(200, {"id": job_id, "provider": body["provider"],
                                        "device": body["device"], "status": "QUEUED"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":  # handy for trying mgym by hand
    import time

    with FakeQlyAPI() as api:
        print(api.url, flush=True)
        while True:
            time.sleep(3600)
