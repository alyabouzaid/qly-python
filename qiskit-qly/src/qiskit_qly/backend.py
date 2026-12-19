"""One Qiskit BackendV2 per Qly device."""

from __future__ import annotations

import threading
import warnings
from typing import Any, List, Optional, Sequence, Union

from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.providers import BackendV2, Options
from qiskit.transpiler import Target
from qiskit.transpiler.passes import RemoveBarriers

from qly import Device, Qly

from .counts import BIT_ORDERS, bit_order_for, check_qubit_order_circuit
from .exceptions import BitOrderError, QlyBackendError
from .job import QlyJob
from .target import build_target
from .version import __version__

_ALWAYS_OK = {"measure", "barrier"}


class QlyBackend(BackendV2):
    """A Qly device as a Qiskit backend.

    ``backend.run(circuits, shots=...)`` sends each circuit to Qly as its own
    job and returns a :class:`QlyJob`. Circuits with gates outside the backend's
    Target are translated first, so a plain ``QuantumCircuit`` runs as is.
    """

    def __init__(self, client: Qly, device: Device, provider: Any = None) -> None:
        super().__init__(
            provider=provider,
            name=device.id,
            description=device.description or device.name,
            backend_version=__version__,
        )
        self._client = client
        self._device = device
        self._tls = threading.local()  # lets a primitive see which Qly jobs it caused
        self._target = build_target(device.raw, max(device.qubits, 1))
        smin, smax = device.raw.get("shots_min"), device.raw.get("shots_max")
        if smin or smax:
            self.options.set_validator("shots", (int(smin or 1), int(smax or 10**9)))

    # -- what Qiskit asks of a backend -------------------------------------

    @classmethod
    def _default_options(cls) -> Options:
        return Options(shots=1024, bit_order=None, poll_interval=2.0, timeout=600.0)

    @property
    def target(self) -> Target:
        return self._target

    @property
    def max_circuits(self) -> Optional[int]:
        return None

    # -- Qly specifics -------------------------------------------------------

    @property
    def client(self) -> Qly:
        return self._client

    @property
    def device(self) -> Device:
        return self._device

    @property
    def qly_provider(self) -> str:
        """Qly's provider key for this device, e.g. ``"ibm"`` or ``"aws"``."""
        return self._device.provider

    @property
    def is_simulator(self) -> bool:
        return self._device.is_simulator

    @property
    def bit_order(self) -> Optional[str]:
        """How this device orders counts: ``"qiskit"``, ``"qubit"`` or None (unknown)."""
        return self.options.bit_order or bit_order_for(self.qly_provider)

    def __repr__(self) -> str:
        return f"<QlyBackend {self.qly_provider}:{self.name} ({self._device.qubits} qubits)>"

    def _needs(self, method: str) -> Any:
        fn = getattr(self._client, method, None)
        if fn is None:
            raise QlyBackendError(
                f"backend.{method}() needs a qly-sdk release whose client has {method}(); "
                f"the installed one does not."
            )
        return fn

    def calibration(self) -> Any:
        """Qly's live calibration readout for this device (a ``qly.Calibration``)."""
        return self._needs("calibration")(self._device.id)

    def to_qasm(self, circuit: QuantumCircuit) -> str:
        """The OpenQASM 2 this backend would send for ``circuit``."""
        return qasm2.dumps(self._prepare(circuit))

    def estimate(self, circuit: QuantumCircuit, shots: Optional[int] = None) -> Any:
        """Qly's price for running ``circuit``, without submitting anything (a ``qly.Estimate``)."""
        return self._needs("estimate")(
            self.to_qasm(circuit),
            provider=self.qly_provider,
            device=self._device.id,
            shots=int(shots or self.options.shots),
        )

    def _prepare(self, circuit: QuantumCircuit) -> QuantumCircuit:
        if circuit.num_parameters:
            raise QlyBackendError(
                f"Circuit '{circuit.name}' has unbound parameters "
                f"{[p.name for p in circuit.parameters]}. Bind them first, or use QlySamplerV2."
            )
        if circuit.num_qubits > self._target.num_qubits:
            raise QlyBackendError(
                f"Circuit '{circuit.name}' uses {circuit.num_qubits} qubits; {self.name} has "
                f"{self._target.num_qubits}."
            )
        names = {inst.operation.name for inst in circuit.data}
        if not names <= set(self._target.operation_names) | _ALWAYS_OK:
            circuit = transpile(circuit, target=self._target, optimization_level=1)
        return RemoveBarriers()(circuit)

    def run(
        self,
        run_input: Union[QuantumCircuit, Sequence[QuantumCircuit]],
        **options: Any,
    ) -> QlyJob:
        circuits: List[QuantumCircuit] = (
            [run_input] if isinstance(run_input, QuantumCircuit) else list(run_input)
        )
        unknown = set(options) - set(self.options.keys()) - {"seed_simulator", "memory"}
        if unknown:
            raise QlyBackendError(f"Unknown run options for Qly: {sorted(unknown)}")
        if options.get("memory"):
            raise QlyBackendError("Qly returns counts, not per-shot memory.")
        if "seed_simulator" in options and options["seed_simulator"] is not None:
            warnings.warn("Qly devices take no simulator seed; seed_simulator is ignored.", stacklevel=2)

        shots = int(options.get("shots") or self.options.shots)
        order = options.get("bit_order") or self.bit_order
        if order is None:
            raise BitOrderError(
                f"Qly does not say which end of a counts key is qubit 0 for provider "
                f"'{self.qly_provider}', and Qly passes counts through unchanged. Pass "
                f"bit_order='qiskit' (highest clbit leftmost) or 'qubit' (lowest measured qubit "
                f"leftmost) once you have checked which this device uses."
            )
        if order not in BIT_ORDERS:
            raise BitOrderError(f"bit_order must be one of {BIT_ORDERS}, got {order!r}.")
        if self._device.raw.get("access_required"):
            warnings.warn(
                f"Qly says your account is not entitled to {self.name} yet; the submit may be refused.",
                stacklevel=2,
            )

        prepared, qasms = [], []
        for circ in circuits:
            if not any(inst.operation.name == "measure" for inst in circ.data):
                raise QlyBackendError(
                    f"Circuit '{circ.name}' has no measurements, so there is nothing to count."
                )
            p = self._prepare(circ)
            if order == "qubit":
                check_qubit_order_circuit(p)
            prepared.append(p)
            qasms.append(qasm2.dumps(p))

        jobs = [
            self._client.submit(q, provider=self.qly_provider, device=self._device.id, shots=shots)
            for q in qasms
        ]
        job = QlyJob(
            self,
            jobs,
            prepared,
            bit_order=order,
            shots=shots,
            poll_interval=float(options.get("poll_interval", self.options.poll_interval)),
            timeout=float(options.get("timeout", self.options.timeout)),
        )
        recorder = getattr(self._tls, "recorder", None)
        if recorder is not None:
            recorder.append(job)
        return job
