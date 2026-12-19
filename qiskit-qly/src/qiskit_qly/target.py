"""Building a Qiskit Target for a Qly device.

Qly compiles for the device on its own side: IBM circuits are transpiled to the
backend's ISA, Braket circuits go through Braket's compiler, IonQ's through the
IonQ converter. What Qly needs from the client is OpenQASM 2 in a gate set every
one of those routes reads. So by default the Target describes that gate set,
with no coupling map, and Qly does layout and routing per device.

When the device listing carries a ``target`` block (``basis_gates``,
``coupling_map``, optional ``durations`` in seconds and ``errors``), the Target
is built from that instead, so the transpiler can place the circuit itself.
Qly's /api/v1/devices does not send one yet.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from qiskit.circuit import Measure, Parameter
from qiskit.circuit.library import (
    CCXGate,
    CXGate,
    CZGate,
    HGate,
    RXGate,
    RYGate,
    RZGate,
    SdgGate,
    SGate,
    SwapGate,
    SXdgGate,
    SXGate,
    TdgGate,
    TGate,
    XGate,
    YGate,
    ZGate,
)
from qiskit.transpiler import InstructionProperties, Target

_theta = Parameter("θ")

#: Every gate all of Qly's OpenQASM 2 routes read, as Qiskit gates.
PORTABLE_GATES: Dict[str, Any] = {
    "h": HGate(),
    "x": XGate(),
    "y": YGate(),
    "z": ZGate(),
    "s": SGate(),
    "sdg": SdgGate(),
    "t": TGate(),
    "tdg": TdgGate(),
    "sx": SXGate(),
    "sxdg": SXdgGate(),
    "rx": RXGate(_theta),
    "ry": RYGate(_theta),
    "rz": RZGate(_theta),
    "cx": CXGate(),
    "cz": CZGate(),
    "swap": SwapGate(),
    "ccx": CCXGate(),
}


def portable_target(num_qubits: int, description: Optional[str] = None) -> Target:
    """Qly's portable gate set on ``num_qubits`` qubits, all pairs allowed."""
    target = Target(description=description, num_qubits=num_qubits)
    for gate in PORTABLE_GATES.values():
        target.add_instruction(gate)  # properties=None: on every qubit / pair
    target.add_instruction(Measure())
    return target


def _edges(coupling_map: Iterable[Sequence[int]]) -> List[tuple]:
    return [(int(a), int(b)) for a, b in coupling_map]


def target_from_spec(num_qubits: int, spec: Mapping[str, Any], description: Optional[str] = None) -> Target:
    """A Target from a device's published ``target`` block.

    ``spec`` keys: ``basis_gates`` (names from the portable set), ``coupling_map``
    (directed pairs; absent means all-to-all), ``durations`` (gate -> seconds),
    ``errors`` (gate -> error rate). Gates outside the portable set are skipped,
    since Qly could not read them back in OpenQASM 2.
    """
    names = [g for g in spec.get("basis_gates") or PORTABLE_GATES if g in PORTABLE_GATES]
    coupling = spec.get("coupling_map")
    edges = _edges(coupling) if coupling else None
    durations: Dict[str, float] = dict(spec.get("durations") or {})
    errors: Dict[str, float] = dict(spec.get("errors") or {})

    target = Target(description=description, num_qubits=num_qubits)
    for name in names:
        gate = PORTABLE_GATES[name]
        props = InstructionProperties(duration=durations.get(name), error=errors.get(name))
        if gate.num_qubits == 1:
            target.add_instruction(gate, {(q,): props for q in range(num_qubits)})
        elif gate.num_qubits == 2 and edges is not None:
            target.add_instruction(gate, {e: props for e in edges})
        else:
            target.add_instruction(gate)
    m = InstructionProperties(duration=durations.get("measure"), error=errors.get("measure"))
    target.add_instruction(Measure(), {(q,): m for q in range(num_qubits)})
    return target


def build_target(device_raw: Mapping[str, Any], num_qubits: int) -> Target:
    desc = device_raw.get("name") or device_raw.get("id")
    spec = device_raw.get("target")
    if isinstance(spec, dict) and spec:
        return target_from_spec(num_qubits, spec, description=desc)
    return portable_target(num_qubits, description=desc)
