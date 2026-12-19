import json
from importlib.metadata import entry_points

import numpy as np
import pytest
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister, transpile
from qiskit.circuit import Parameter
from qiskit.quantum_info import SparsePauliOp

from qiskit_qly import (
    PORTABLE_GATES,
    BitOrderError,
    QlyBackendError,
    QlyEstimatorV2,
    QlyJobError,
    QlyProvider,
    QlySamplerV2,
)
from qiskit_qly.target import target_from_spec

SV1 = "arn:aws:braket:::device/quantum-simulator/amazon/sv1"
CEPHEUS = "arn:aws:braket:us-west-1::device/qpu/rigetti/Cepheus-1-108Q"


def bell():
    qc = QuantumCircuit(2, 2)
    qc.h(0)
    qc.cx(0, 1)
    qc.measure([0, 1], [0, 1])
    return qc


def x_on_q0(n=3):
    qc = QuantumCircuit(n, n)
    qc.x(0)
    qc.measure(range(n), range(n))
    return qc


# -- provider -----------------------------------------------------------------


def test_lists_gate_model_backends_only(provider):
    names = {(b.qly_provider, b.name) for b in provider.backends()}
    assert ("clifft", "clifft-sim") in names
    assert ("dwave", "Advantage_system6.4") not in names  # annealer
    assert ("azure", "microsoft.estimator") not in names  # 0 qubits


def test_filters(provider):
    assert all(b.is_simulator for b in provider.backends(simulator=True))
    assert {b.qly_provider for b in provider.backends(provider="aws")} == {"aws"}


def test_ambiguous_name_needs_provider(provider):
    with pytest.raises(QlyBackendError, match="several providers"):
        provider.get_backend("simulator")
    assert provider.get_backend("simulator", provider="ionq").qly_provider == "ionq"


def test_unknown_name(provider):
    with pytest.raises(QlyBackendError, match="No Qly device"):
        provider.get_backend("nope")


def test_entry_point_registered():
    eps = entry_points(group="qiskit.providers")
    ep = next(e for e in eps if e.name == "qly")
    assert ep.load() is QlyProvider


# -- target -------------------------------------------------------------------


def test_portable_target(backend_for):
    b = backend_for("ibm_kingston")
    assert b.num_qubits == 156
    assert set(PORTABLE_GATES) | {"measure"} == set(b.target.operation_names)
    assert b.coupling_map is None or len(b.coupling_map.get_edges()) == 0


def test_target_from_spec_routes_on_coupling_map():
    spec = {"basis_gates": ["rz", "sx", "x", "cz"], "coupling_map": [[0, 1], [1, 0], [1, 2], [2, 1]],
            "durations": {"cz": 6.8e-8}, "errors": {"cz": 0.004}}
    t = target_from_spec(3, spec)
    assert t["cz"][(0, 1)].duration == pytest.approx(6.8e-8)
    qc = QuantumCircuit(3)
    qc.h(0)
    qc.cx(0, 2)  # not adjacent: routing must insert swaps
    out = transpile(qc, target=t, optimization_level=0, seed_transpiler=1)
    assert set(out.count_ops()) <= {"rz", "sx", "x", "cz"}
    for inst in out.data:
        if inst.operation.num_qubits == 2:
            pair = tuple(out.find_bit(q).index for q in inst.qubits)
            assert pair in {(0, 1), (1, 0), (1, 2), (2, 1)}


def test_shot_range_from_listing(backend_for):
    b = backend_for(CEPHEUS)
    with pytest.raises(ValueError):
        b.set_options(shots=1)


# -- backend.run and bit order ---------------------------------------------------


def test_bell_on_clifft(backend_for):
    counts = backend_for("clifft-sim").run(bell(), shots=1000).result().get_counts()
    assert set(counts) <= {"00", "11"}
    assert sum(counts.values()) == 1000
    assert min(counts.values()) > 400


@pytest.mark.parametrize("name", ["ibm_kingston", "clifft-sim", SV1, CEPHEUS])
def test_x_on_q0_reads_the_same_everywhere(backend_for, name):
    counts = backend_for(name).run(x_on_q0(), shots=100).result().get_counts()
    assert counts == {"001": 100}


def test_qubit_order_device_with_crossed_measurements(backend_for, fake):
    qc = QuantumCircuit(3, 3)
    qc.x(0)
    qc.measure(0, 2)
    qc.measure(1, 0)
    qc.measure(2, 1)
    counts = backend_for(SV1).run(qc, shots=50).result().get_counts()
    assert counts == {"100": 50}
    # and the device really did answer in qubit order
    assert list(fake.jobs.values())[-1]["counts"] == {"100": 50}


def test_partial_measurement_on_qubit_order_device(backend_for):
    qc = QuantumCircuit(4, 2)
    qc.x(3)
    qc.measure(3, 0)
    qc.measure(1, 1)
    assert backend_for(SV1).run(qc, shots=10).result().get_counts() == {"01": 10}


def test_multiple_registers(backend_for):
    a, b = ClassicalRegister(1, "a"), ClassicalRegister(2, "b")
    qc = QuantumCircuit(QuantumRegister(3), a, b)
    qc.x(1)
    qc.measure(0, a[0])
    qc.measure(1, b[0])
    qc.measure(2, b[1])
    counts = backend_for(SV1).run(qc, shots=10).result().get_counts()
    assert counts == {"01 0": 10}


def test_unknown_bit_order_is_refused(backend_for, fake):
    b = backend_for("ionq.simulator", "azure")
    with pytest.raises(BitOrderError, match="bit_order"):
        b.run(bell())
    assert fake.submitted == []  # nothing billed
    b.run(x_on_q0(2), shots=10, bit_order="qiskit").result()


def test_mid_circuit_measurement_refused_on_qubit_order_device(backend_for, fake):
    qc = QuantumCircuit(2, 2)
    qc.measure(0, 0)
    qc.x(0)
    qc.measure(1, 1)
    with pytest.raises(QlyBackendError, match="after it was measured"):
        backend_for(SV1).run(qc)
    assert fake.submitted == []


def test_no_measurement_refused(backend_for):
    qc = QuantumCircuit(1)
    qc.h(0)
    with pytest.raises(QlyBackendError, match="no measurements"):
        backend_for("clifft-sim").run(qc)


def test_gates_outside_target_are_translated(backend_for, fake):
    qc = QuantumCircuit(2, 2)
    qc.u(0.3, 0.2, 0.1, 0)
    qc.cp(0.5, 0, 1)
    qc.barrier()
    qc.measure([0, 1], [0, 1])
    backend_for("ibm_kingston").run(qc, shots=10).result()
    sent = fake.submitted[-1]["qasm"]
    gates = {ln.split("(")[0].split()[0] for ln in sent.splitlines()[3:] if ln and not ln.startswith(("qreg", "creg"))}
    assert gates <= set(PORTABLE_GATES) | {"measure"}
    assert "barrier" not in sent


def test_unbound_parameters_refused(backend_for):
    qc = QuantumCircuit(1, 1)
    qc.rx(Parameter("a"), 0)
    qc.measure(0, 0)
    with pytest.raises(QlyBackendError, match="unbound"):
        backend_for("clifft-sim").run(qc)


def test_estimate_explains_old_sdk(backend_for, monkeypatch):
    b = backend_for("clifft-sim")
    monkeypatch.setattr(type(b.client), "estimate", None, raising=False)
    with pytest.raises(QlyBackendError, match="qly-sdk release"):
        b.estimate(bell())


def test_unknown_run_option(backend_for):
    with pytest.raises(QlyBackendError, match="Unknown run options"):
        backend_for("clifft-sim").run(bell(), foo=1)


def test_provenance_and_result_metadata(backend_for, fake):
    job = backend_for("ibm_kingston").run([bell(), x_on_q0(2)], shots=20)
    assert job.qly_job_ids == ["job1", "job2"]
    res = job.result()
    assert res.get_counts(1) == {"01": 20}
    p = job.provenance()[0]
    assert p["qly_job_id"] == "job1" and p["device"] == "ibm_kingston"
    assert "OPENQASM 2.0" in p["qasm"]
    assert p["run_facts"]["native_gate_counts"] == {"cz": 1}
    assert res.results[0].qly["qly_job_id"] == "job1"
    assert json.loads(json.dumps(job.provenance()))  # plain JSON, for logs


def test_status_moves_to_done(backend_for):
    job = backend_for("clifft-sim").run(bell(), shots=10)
    assert job.status().name in {"RUNNING", "DONE"}
    job.result()
    assert job.status().name == "DONE"


def test_failed_job_raises(backend_for, fake):
    fake.fail_next = True
    with pytest.raises(QlyJobError, match="Device went offline"):
        backend_for("clifft-sim").run(bell(), shots=10).result()


@pytest.mark.skipif(not hasattr(__import__("qly").Qly, "estimate"), reason="qly-sdk without estimate()")
def test_estimate_prices_the_sent_circuit(backend_for, fake):
    est = backend_for(CEPHEUS).estimate(bell(), shots=100)
    assert est.cost_formatted == "$0.35"


# -- primitives -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["clifft-sim", SV1])
def test_sampler_with_parameters_and_registers(backend_for, name):
    theta = Parameter("θ")
    a, b = ClassicalRegister(1, "a"), ClassicalRegister(1, "b")
    qc = QuantumCircuit(QuantumRegister(2), a, b)
    qc.rx(theta, 0)
    qc.x(1)
    qc.measure(0, a[0])
    qc.measure(1, b[0])
    values = np.array([[0.0], [np.pi], [0.0]])
    res = QlySamplerV2(backend_for(name)).run([(qc, values)], shots=64).result()
    data = res[0].data
    assert data.a.shape == (3,) and data.a.num_shots == 64
    assert data.a.get_counts(0) == {"0": 64}
    assert data.a.get_counts(1) == {"1": 64}
    assert data.b.get_counts() == {"1": 192}
    assert len(res[0].metadata["qly"]) == 3


def test_sampler_bell_counts(backend_for):
    res = QlySamplerV2(backend_for("clifft-sim")).run([bell()], shots=500).result()
    counts = res[0].data.c.get_counts()
    assert set(counts) <= {"00", "11"} and sum(counts.values()) == 500


@pytest.mark.parametrize("name", ["ibm_kingston", SV1])
def test_estimator_bell(backend_for, name):
    qc = QuantumCircuit(2)
    qc.h(0)
    qc.cx(0, 1)
    obs = [SparsePauliOp("ZZ"), SparsePauliOp("XX"), SparsePauliOp("ZI"), SparsePauliOp(["ZZ", "XX"], [0.5, 0.5])]
    est = QlyEstimatorV2(backend_for(name), options={"default_precision": 0.02})
    res = est.run([(qc, obs)]).result()
    evs = res[0].data.evs
    assert evs[0] == pytest.approx(1.0)
    assert evs[1] == pytest.approx(1.0)
    assert abs(evs[2]) < 0.1
    assert evs[3] == pytest.approx(1.0)
    assert len(res.metadata["qly"]) >= 2  # Z basis and X basis jobs


def test_estimator_parameter_sweep(backend_for):
    theta = Parameter("θ")
    qc = QuantumCircuit(1)
    qc.ry(theta, 0)
    est = QlyEstimatorV2(backend_for("clifft-sim"), options={"default_precision": 0.02})
    res = est.run([(qc, SparsePauliOp("Z"), [[0.0], [np.pi]])]).result()
    assert res[0].data.evs == pytest.approx([1.0, -1.0])
