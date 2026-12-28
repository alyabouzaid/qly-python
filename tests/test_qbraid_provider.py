import pytest

pytest.importorskip("qbraid")
pytest.importorskip("qiskit_aer")

from qbraid.runtime import JobStatus, load_job, load_provider
from qbraid.runtime.exceptions import ResourceNotFoundError
from qiskit import QuantumCircuit

from qly.qbraid_provider import QlyDevice, QlyJob, QlyProvider

from .fake_qly_api import FakeQlyAPI


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch):
    with FakeQlyAPI() as fake:
        monkeypatch.setenv("QLY_API_KEY", "qly_test_key")
        monkeypatch.setenv("QLY_BASE_URL", fake.url)
        yield fake


def _x_on_q0(n: int = 4) -> QuantumCircuit:
    qc = QuantumCircuit(n, n)
    qc.x(0)
    qc.measure(range(n), range(n))
    return qc


def test_registered_with_qbraid(api: FakeQlyAPI) -> None:
    provider = load_provider("qly")
    assert isinstance(provider, QlyProvider)


def test_lists_gate_model_devices_only(api: FakeQlyAPI) -> None:
    ids = [d.id for d in QlyProvider().get_devices()]
    assert ids == ["clifft:clifft-sim", "aws:arn:aws:braket:::device/quantum-simulator/amazon/sv1"]


def test_get_device_by_full_or_bare_id(api: FakeQlyAPI) -> None:
    provider = QlyProvider()
    assert provider.get_device("clifft:clifft-sim").id == "clifft:clifft-sim"
    device = provider.get_device("clifft-sim")
    assert isinstance(device, QlyDevice)
    assert device.num_qubits == 32
    assert device.profile.simulator is True
    with pytest.raises(ResourceNotFoundError, match="No Qly device"):
        provider.get_device("nope")


def test_run_sends_qasm_and_returns_qiskit_order(api: FakeQlyAPI) -> None:
    device = QlyProvider().get_device("clifft:clifft-sim")
    job = device.run(_x_on_q0(), shots=100)
    assert isinstance(job, QlyJob)
    assert api.submitted[0]["provider"] == "clifft"
    assert api.submitted[0]["device"] == "clifft-sim"
    assert api.submitted[0]["shots"] == 100
    assert api.submitted[0]["qasm"].startswith("OPENQASM 2.0;")
    assert job.status() == JobStatus.COMPLETED
    assert job.result().data.get_counts() == {"0001": 100}


def test_braket_counts_come_back_in_qiskit_order(api: FakeQlyAPI) -> None:
    device = QlyProvider().get_device("aws:arn:aws:braket:::device/quantum-simulator/amazon/sv1")
    assert device.run(_x_on_q0(), shots=50).result().data.get_counts() == {"0001": 50}


def test_batch_is_one_qly_job_per_circuit(api: FakeQlyAPI) -> None:
    device = QlyProvider().get_device("clifft-sim")
    jobs = device.run([_x_on_q0(2), _x_on_q0(3)], shots=10)
    assert isinstance(jobs, list) and len(jobs) == 2
    assert len(api.submitted) == 2


def test_load_job_by_id_reads_provider_from_the_job(api: FakeQlyAPI) -> None:
    device = QlyProvider().get_device("aws:arn:aws:braket:::device/quantum-simulator/amazon/sv1")
    job_id = device.run(_x_on_q0(), shots=20).id
    reloaded = load_job(job_id, provider="qly", provider_job_ids=[job_id])
    assert isinstance(reloaded, QlyJob)
    assert reloaded.result().data.get_counts() == {"0001": 20}
    assert reloaded.execution_time_s() == pytest.approx(0.0125)
