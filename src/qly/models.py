"""Typed data objects returned by the client.

These are thin wrappers over the JSON the API sends back. Unknown fields are
preserved on ``.raw`` so the library keeps working when the server adds things.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

_DONE_STATES = {"COMPLETED", "DONE"}
_FAILED_STATES = {"FAILED", "ERROR", "CANCELLED"}


@dataclass
class Device:
    """A quantum device you can target in :meth:`Qly.submit`."""

    provider: str
    id: str
    name: str
    qubits: int
    type: str  # "real" or "simulator"
    status: str = "unknown"
    description: str | None = None
    price: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_simulator(self) -> bool:
        return self.type == "simulator"

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Device:
        return cls(
            provider=d.get("provider", ""),
            id=d.get("id", ""),
            name=d.get("name", ""),
            qubits=int(d.get("qubits", 0) or 0),
            type=d.get("type", "unknown"),
            status=d.get("status", "unknown"),
            description=d.get("description"),
            price=d.get("price"),
            raw=d,
        )


@dataclass
class Balance:
    """Prepaid credit on the account."""

    cents: int
    usd: float
    formatted: str

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Balance:
        cents = int(d.get("balance_cents", 0) or 0)
        return cls(
            cents=cents,
            usd=float(d.get("balance_usd", cents / 100)),
            formatted=d.get("balance_formatted", f"${cents / 100:.2f}"),
        )


@dataclass
class Job:
    """A submitted job. Refresh it with :meth:`Qly.get_job`."""

    id: str
    provider: str | None = None
    device: str | None = None
    status: str = "UNKNOWN"
    shots: int | None = None
    primitive: str | None = None
    results: dict[str, Any] | None = None
    error: Any = None
    qasm: str | None = None
    estimated_cost_usd: float | None = None
    cost_cents: int | None = None
    created_at: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def done(self) -> bool:
        """True once the job has reached a terminal state (success or failure)."""
        if self.raw.get("done") is True:
            return True
        return self.status.upper() in _DONE_STATES or self.status.upper() in _FAILED_STATES

    @property
    def succeeded(self) -> bool:
        return self.status.upper() in _DONE_STATES

    @property
    def failed(self) -> bool:
        return self.status.upper() in _FAILED_STATES

    @property
    def run_facts(self) -> RunFacts:
        """What the device reported about this run.

        The compiled circuit, which physical qubits it landed on and how long it
        spent there. Empty until the job finishes, and sparse on devices that
        publish little — check a field for None rather than assuming it is set.
        """
        return RunFacts.from_json(self.raw.get("run_facts"))

    @property
    def counts(self) -> dict[str, int] | None:
        """Measurement histogram, if the job produced one (Sampler jobs)."""
        if isinstance(self.results, dict):
            counts = self.results.get("counts")
            if isinstance(counts, dict):
                return counts
        return None

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Job:
        return cls(
            id=str(d.get("id", "")),
            provider=d.get("provider"),
            device=d.get("device"),
            status=str(d.get("status", "UNKNOWN")),
            shots=d.get("shots"),
            primitive=d.get("primitive"),
            results=d.get("results"),
            error=d.get("error"),
            qasm=d.get("qasm"),
            estimated_cost_usd=d.get("estimated_cost_usd"),
            cost_cents=d.get("cost_cents"),
            created_at=d.get("created_at"),
            raw=d,
        )


@dataclass
class RunFacts:
    """What the device reported about the run it actually performed.

    Every field is a number a provider measured or a fact it stated. A fact the
    provider did not report is ``None`` (or an empty dict/list), never a
    plausible-looking default — ``None`` means "the device did not say", which
    is not the same as zero.
    """

    shots: int | None = None
    #: Time on the device itself, in milliseconds, excluding queueing.
    execution_ms: float | None = None
    predicted_ms: float | None = None
    #: QPU seconds the device actually reported. None when the provider
    #: withheld the figure and Qly billed from an estimate instead.
    qpu_seconds: float | None = None
    #: What the account was billed, measured or not. Equal to qpu_seconds when
    #: the device reported it; set alone when it did not.
    billed_qpu_seconds: float | None = None
    #: Queue plus execution, on the provider's own clock.
    queue_and_run_ms: float | None = None
    measured_qubits: list[int] = field(default_factory=list)
    #: Which physical qubits the vendor's compiler chose.
    physical_qubits: list[int] = field(default_factory=list)
    #: The circuit the device actually ran, as native OpenQASM.
    native_qasm: str | None = None
    #: Gate histogram of that native circuit.
    native_gate_counts: dict[str, int] = field(default_factory=dict)
    qubits_requested: int | None = None
    rewiring: str | None = None
    #: Gate histogram the device reported itself (IonQ).
    gate_counts: dict[str, int] = field(default_factory=dict)
    device_warning: str | None = None
    #: IonQ's error-mitigated distribution, as state -> probability, when it
    #: sent one. Verbatim from the device: compare it against ``Job.counts``
    #: rather than treating it as already applied to them.
    debiased_probabilities: dict[str, float] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def two_qubit_gates(self) -> int:
        """How many two-qubit native gates the compiler emitted.

        The usual proxy for how much a NISQ run will be degraded by noise, since
        entangling gates dominate the error budget. Counts the native names the
        current providers emit; an unrecognised entangler is not counted, so
        treat this as a floor.
        """
        two_q = {"cz", "cx", "cnot", "ecr", "zz", "rzz", "xx", "ms", "gpi2_2q", "iswap", "swap"}
        return sum(n for g, n in self.native_gate_counts.items() if g.lower() in two_q)

    @classmethod
    def from_json(cls, d: dict[str, Any] | None) -> RunFacts:
        d = d or {}
        return cls(
            shots=d.get("shots"),
            execution_ms=d.get("execution_ms"),
            predicted_ms=d.get("predicted_ms"),
            qpu_seconds=d.get("qpu_seconds"),
            billed_qpu_seconds=d.get("billed_qpu_seconds"),
            queue_and_run_ms=d.get("queue_and_run_ms"),
            measured_qubits=list(d.get("measured_qubits") or []),
            physical_qubits=list(d.get("physical_qubits") or []),
            native_qasm=d.get("native_qasm"),
            native_gate_counts=dict(d.get("native_gate_counts") or {}),
            qubits_requested=d.get("qubits_requested"),
            rewiring=d.get("rewiring"),
            gate_counts=dict(d.get("gate_counts") or {}),
            device_warning=d.get("device_warning"),
            debiased_probabilities=dict(d.get("debiased_probabilities") or {}),
            raw=d,
        )


@dataclass
class Estimate:
    """What a run will cost, before it runs.

    ``exact`` is the field to branch on. Per-shot and per-task billing is known
    before the job runs; per-QPU-second billing is not, because nobody knows how
    long the QPU will hold the circuit until it has. Those devices return
    ``exact=False`` with a ``cost_range_cents`` and a ``note`` instead of
    dressing an estimate up as a price.

    IBM devices also carry ``resource_units``: the run in IBM's resource units
    (1 RU = 1 minute of QPU time), which is how IBM counts usage. On your own
    IBM account it is what the run takes from your allocation, by IBM's rule of
    thumb (``resource_units_basis == "ibm_rule_of_thumb"``); Qly charges
    nothing there. On Qly's account it is the RU equivalent of what Qly holds
    (``"qly_billing"``), and ``cost_cents`` stays the price.
    """

    provider: str
    device: str
    device_name: str | None = None
    shots: int | None = None
    billing: str | None = None
    exact: bool = False
    cost_cents: int | None = None
    cost_usd: float | None = None
    cost_formatted: str | None = None
    cost_range_cents: dict[str, int] | None = None
    note: str | None = None
    balance_cents: int | None = None
    sufficient_balance: bool | None = None
    resource_units: float | None = None
    resource_units_max: float | None = None
    resource_units_basis: str | None = None
    warnings: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Estimate:
        return cls(
            provider=d.get("provider", ""),
            device=d.get("device", ""),
            device_name=d.get("device_name"),
            shots=d.get("shots"),
            billing=d.get("billing"),
            exact=bool(d.get("exact")),
            cost_cents=d.get("cost_cents"),
            cost_usd=d.get("cost_usd"),
            cost_formatted=d.get("cost_formatted"),
            cost_range_cents=d.get("cost_range_cents"),
            note=d.get("note"),
            balance_cents=d.get("balance_cents"),
            sufficient_balance=d.get("sufficient_balance"),
            resource_units=d.get("resource_units"),
            resource_units_max=d.get("resource_units_max"),
            resource_units_basis=d.get("resource_units_basis"),
            warnings=list(d.get("warnings") or []),
            raw=d,
        )


@dataclass
class CalibrationMetric:
    """One published number about a device's current health."""

    label: str
    value: Any
    unit: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> CalibrationMetric:
        return cls(
            label=d.get("label", ""),
            value=d.get("value"),
            unit=d.get("unit"),
            raw=d,
        )


@dataclass
class Calibration:
    """Live calibration for one device, where the provider publishes it.

    ``source`` says where the numbers came from — ``"simulator"`` means there is
    no hardware calibration to report, and an empty ``metrics`` list means the
    provider does not publish any, not that the device is perfect.
    """

    device: str
    device_name: str | None = None
    provider: str | None = None
    type: str | None = None
    qubits: int | None = None
    source: str | None = None
    fetched_at: str | None = None
    connectivity: str | None = None
    technology: str | None = None
    note: str | None = None
    metrics: list[CalibrationMetric] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_live(self) -> bool:
        """True when the provider published real calibration, not just a spec."""
        return bool(self.metrics) and self.source not in (None, "simulator", "spec")

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Calibration:
        return cls(
            device=d.get("device", ""),
            device_name=d.get("device_name"),
            provider=d.get("provider"),
            type=d.get("type"),
            qubits=d.get("qubits"),
            source=d.get("source"),
            fetched_at=d.get("fetchedAt") or d.get("fetched_at"),
            connectivity=d.get("connectivity"),
            technology=d.get("technology"),
            note=d.get("note"),
            metrics=[
                CalibrationMetric.from_json(m)
                for m in (d.get("metrics") or [])
                if isinstance(m, dict)
            ],
            raw=d,
        )


def devices_from_json(payload: dict[str, Any]) -> list[Device]:
    return [Device.from_json(d) for d in payload.get("devices", [])]


def jobs_from_json(payload: dict[str, Any]) -> list[Job]:
    return [Job.from_json(j) for j in payload.get("jobs", [])]
