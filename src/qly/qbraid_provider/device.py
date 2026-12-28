"""A Qly device as a qBraid ``QuantumDevice``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qbraid.programs import ExperimentType, ProgramSpec
from qbraid.runtime import DeviceStatus, QuantumDevice, QuantumJob, TargetProfile
from qiskit import QuantumCircuit, transpile
from qiskit.qasm2 import dumps

from ..models import Device
from .job import QlyJob

if TYPE_CHECKING:
    from .provider import QlyProvider

#: The gates of the original OpenQASM 2.0 qelib1.inc (Cross et al., 2017).
#: Circuits are lowered to these before serializing, so the QASM Qly receives
#: parses with any qelib1.inc. Newer names such as rzz, rxx or sx are rewritten,
#: because Qiskit's exporter writes them as if qelib1.inc defined them and a
#: strict parser rejects them.
QELIB1_BASIS = [
    "id", "x", "y", "z", "h", "s", "sdg", "t", "tdg", "rx", "ry", "rz",
    "u1", "u2", "u3", "cx", "cy", "cz", "ch", "ccx", "crz", "cu1", "cu3",
    "measure", "reset",
]


def device_id_for(device: Device) -> str:
    """The id a qBraid user types: ``provider:device``, e.g. ``clifft:clifft-sim``."""
    return f"{device.provider}:{device.id}"


def _profile(device: Device) -> TargetProfile:
    return TargetProfile(
        device_id=device_id_for(device),
        simulator=device.is_simulator,
        experiment_type=ExperimentType.GATE_MODEL,
        num_qubits=device.qubits or None,
        program_spec=ProgramSpec(QuantumCircuit),
        provider_name="qly",
    )


class QlyDevice(QuantumDevice):
    """One device from ``GET /api/v1/devices``.

    ``submit`` sends each circuit as its own Qly job, so every circuit is billed,
    rate-limited and shown on the Jobs page exactly like any other SDK run.
    """

    def __init__(self, device: Device, *, provider: QlyProvider) -> None:
        super().__init__(_profile(device))
        self._qly_device = device
        self._provider = provider

    @property
    def qly_provider(self) -> str:
        return self._qly_device.provider

    @property
    def qly_device(self) -> Device:
        return self._qly_device

    def status(self) -> DeviceStatus:
        status = self._qly_device.status.lower()
        if status == "online":
            return DeviceStatus.ONLINE
        if status == "offline":
            return DeviceStatus.OFFLINE
        # Qly reports online or offline today; anything else is not a promise
        # that the device will take a job.
        return DeviceStatus.UNAVAILABLE

    def transform(self, run_input: QuantumCircuit) -> QuantumCircuit:
        # optimization_level=0 keeps the circuit's structure, which benchmarks
        # depend on; only gates outside qelib1.inc are rewritten.
        return transpile(
            run_input, basis_gates=QELIB1_BASIS, optimization_level=0, num_processes=1
        )

    def submit(
        self,
        run_input: QuantumCircuit | list[QuantumCircuit],
        *,
        shots: int | None = None,
        **kwargs: Any,
    ) -> QuantumJob | list[QuantumJob]:
        circuits = run_input if isinstance(run_input, list) else [run_input]
        jobs: list[QuantumJob] = [
            self._submit_one(circuit, shots=shots or 1024) for circuit in circuits
        ]
        return jobs if isinstance(run_input, list) else jobs[0]

    def _submit_one(self, circuit: QuantumCircuit, *, shots: int) -> QlyJob:
        job = self._provider.client.submit(
            dumps(circuit),
            provider=self.qly_provider,
            device=self._qly_device.id,
            shots=shots,
        )
        return QlyJob(
            job.id,
            device=self,
            client=self._provider.client,
            qly_provider=self.qly_provider,
            snapshot=job,
        )
