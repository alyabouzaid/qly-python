"""Turning Qly's counts into Qiskit's bit order.

Qly does not reorder measurement outcomes; each provider's own convention comes
through as is. Two conventions are in use:

* ``"qiskit"``: the key is the classical register, highest clbit leftmost, as
  Qiskit prints it. IBM and Qly's Clifft simulator return this.
* ``"qubit"``: the key is one character per *measured qubit*, lowest qubit
  leftmost, whatever classical bit the circuit measured it into. Amazon Braket
  returns this, and so does everything Qly reaches through Braket (IonQ,
  Rigetti, IQM, AQT).

Everything else is unknown, and the plugin refuses rather than guess: a
backwards histogram looks exactly like a right one.
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Tuple

from qiskit import QuantumCircuit

from .exceptions import BitOrderError, QlyBackendError

#: Provider key -> bit order. Mirrors how Qly itself labels counts per provider.
PROVIDER_BIT_ORDER: Dict[str, str] = {
    "aws": "qubit",
    "rigetti": "qubit",
    "ionq": "qubit",
    "ibm": "qiskit",
    "clifft": "qiskit",
}

BIT_ORDERS = ("qiskit", "qubit")


def bit_order_for(provider: str) -> Optional[str]:
    return PROVIDER_BIT_ORDER.get(provider)


def measurement_map(circuit: QuantumCircuit) -> List[Tuple[int, int]]:
    """(qubit, clbit) for every measurement, in circuit order."""
    out: List[Tuple[int, int]] = []
    for inst in circuit.data:
        if inst.operation.name == "measure":
            q = circuit.find_bit(inst.qubits[0]).index
            c = circuit.find_bit(inst.clbits[0]).index
            out.append((q, c))
    return out


def check_qubit_order_circuit(circuit: QuantumCircuit) -> List[Tuple[int, int]]:
    """Measurements of a circuit bound for a qubit-ordered provider.

    Such providers report one outcome per measured qubit, so a qubit measured
    twice, two qubits written to one clbit, or a gate after a measurement cannot
    be mapped back to classical bits. Those are refused here, before anything
    is billed.
    """
    mmap = measurement_map(circuit)
    seen_q, seen_c = set(), set()
    for q, c in mmap:
        if q in seen_q:
            raise QlyBackendError(
                f"Qubit {q} is measured more than once. This device returns one outcome per "
                "measured qubit, so repeated or mid-circuit measurement cannot be read back."
            )
        if c in seen_c:
            raise QlyBackendError(f"Classical bit {c} is written by more than one measurement.")
        seen_q.add(q)
        seen_c.add(c)
    measured_done: set = set()
    for inst in circuit.data:
        name = inst.operation.name
        qs = {circuit.find_bit(b).index for b in inst.qubits}
        if name == "measure":
            measured_done |= qs
        elif name != "barrier" and qs & measured_done:
            raise QlyBackendError(
                f"'{name}' acts on a qubit after it was measured. This device only measures at "
                "the end of the circuit."
            )
    return mmap


def _clean_key(key: str) -> str:
    key = key.replace(" ", "")
    if key.startswith("0x"):
        return bin(int(key, 16))[2:]
    return key


def to_qiskit_counts(
    raw: Mapping[str, int],
    circuit: QuantumCircuit,
    order: str,
) -> Dict[str, int]:
    """Counts keyed over all of ``circuit``'s clbits, highest clbit leftmost.

    Clbits the circuit never measured read 0, as they would on a Qiskit
    simulator.
    """
    n = circuit.num_clbits
    if order not in BIT_ORDERS:
        raise BitOrderError(f"Unknown bit order {order!r}; use one of {BIT_ORDERS}.")
    out: Dict[str, int] = {}
    if order == "qiskit":
        for key, val in raw.items():
            k = _clean_key(key)
            if len(k) > n:
                raise BitOrderError(
                    f"Counts key {key!r} has {len(k)} bits but the circuit has {n} clbits."
                )
            k = k.zfill(n)
            out[k] = out.get(k, 0) + int(val)
        return out

    mmap = measurement_map(circuit)
    by_qubit = sorted(mmap)  # outcome position j <-> j-th measured qubit, ascending
    width = len(by_qubit)
    for key, val in raw.items():
        k = _clean_key(key)
        if len(k) != width:
            raise BitOrderError(
                f"Counts key {key!r} has {len(k)} bits but the circuit measures {width} qubits, "
                "so the outcomes cannot be matched to qubits."
            )
        bits = ["0"] * n
        for j, (_q, c) in enumerate(by_qubit):
            bits[n - 1 - c] = k[j]
        s = "".join(bits)
        out[s] = out.get(s, 0) + int(val)
    return out


def split_registers(counts: Mapping[str, int], circuit: QuantumCircuit) -> Dict[str, Dict[str, int]]:
    """Per classical register counts, each keyed highest bit leftmost."""
    n = circuit.num_clbits
    out: Dict[str, Dict[str, int]] = {}
    for creg in circuit.cregs:
        idx = [circuit.find_bit(b).index for b in creg]
        reg: Dict[str, int] = {}
        for key, val in counts.items():
            s = "".join(key[n - 1 - i] for i in reversed(idx))
            reg[s] = reg.get(s, 0) + val
        out[creg.name] = reg
    return out
