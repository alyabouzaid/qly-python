import pytest

from qly._bit_order import UnknownBitOrderError, bit_order_for, to_qiskit_order


def test_qiskit_order_providers_pass_through() -> None:
    assert to_qiskit_order({"0001": 5}, "clifft") == {"0001": 5}
    assert to_qiskit_order({"0001": 5}, "ibm") == {"0001": 5}


def test_braket_order_is_reversed() -> None:
    # x on q[0] of 4 qubits: Braket says "1000", Qiskit says "0001".
    assert to_qiskit_order({"1000": 3, "0000": 1}, "aws") == {"0001": 3, "0000": 1}
    assert bit_order_for("ionq") == "q0-left"


def test_unknown_provider_is_refused_not_guessed() -> None:
    with pytest.raises(UnknownBitOrderError, match="azure"):
        to_qiskit_order({"01": 1}, "azure")
