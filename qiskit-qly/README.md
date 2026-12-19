# qiskit-qly

Run Qiskit circuits on [Qly](https://qly.app): every device your Qly key can
reach (IBM, IonQ, Amazon Braket devices such as Rigetti and IQM, Clifft and the
Braket simulators) as a Qiskit `BackendV2`, with `SamplerV2` and `EstimatorV2`
on top. One key, one prepaid balance, no per-provider accounts.

```bash
pip install qiskit-qly
```

It installs [`qly-sdk`](https://pypi.org/project/qly-sdk/) and Qiskit (1.2 or
later, 2.x included).

## Five lines

```python
from qiskit import QuantumCircuit
from qiskit_qly import QlyProvider
qc = QuantumCircuit(2, 2); qc.h(0); qc.cx(0, 1); qc.measure([0, 1], [0, 1])
backend = QlyProvider().get_backend("clifft-sim")      # free simulator
print(backend.run(qc, shots=1000).result().get_counts())  # {'00': 507, '11': 493}
```

The key comes from `QLY_API_KEY` (or `QlyProvider(api_key="qly_live_...")`).
Create one at <https://qly.app/settings/api-keys>. Jobs are billed to that
key's Qly balance; `clifft-sim` and the Braket simulators are free.

## Picking a device

```python
provider = QlyProvider()
provider.backends()                          # everything your key can reach
provider.backends(simulator=False)           # real hardware only
provider.backends(provider="aws")            # Qly's provider key: ibm, aws, ionq, clifft, azure...
backend = provider.get_backend("ibm_kingston")
```

A backend's `name` is Qly's device id, the same id `qly devices` prints. Braket
ids are ARNs. When two providers use the same id (`"simulator"`), pass
`provider=` to `get_backend`.

## What it costs, before it runs

```python
est = backend.estimate(qc, shots=100)   # nothing is submitted
print(est.cost_formatted, est.exact)    # '$0.35' True
```

`est.exact` is False on per-QPU-second devices, which can only give a range
until the run has happened. See the `qly-sdk` README for details.

## Sampler and Estimator

```python
from qiskit.circuit import Parameter
from qiskit.quantum_info import SparsePauliOp
from qiskit_qly import QlySamplerV2, QlyEstimatorV2

sampler = QlySamplerV2(backend)
result = sampler.run([qc], shots=1000).result()
print(result[0].data.c.get_counts())

theta = Parameter("θ")
ansatz = QuantumCircuit(2); ansatz.ry(theta, 0); ansatz.cx(0, 1)
estimator = QlyEstimatorV2(backend, options={"default_precision": 0.03})
result = estimator.run([(ansatz, [SparsePauliOp("ZZ"), SparsePauliOp("XX")], [[0.0], [1.0]])]).result()
print(result[0].data.evs)
```

Each parameter set is its own Qly job. The estimator measures each group of
commuting Paulis in its own basis, so a pub costs one job per group per
parameter set, with `1/precision²` shots each. On hardware billed per task
(Braket charges a task fee) that adds up: check `backend.estimate()` first.

## What ran, and where

Every result says which Qly jobs produced it:

```python
job = backend.run(qc, shots=100)
job.qly_job_ids          # ['d4a…'] — the same ids `qly job <id>` and qly.app show
job.provenance()         # per circuit: device, status, cost, the QASM sent, run facts
result = sampler.run([qc]).result()
result[0].metadata["qly"]            # the same records, per pub
estimator_result.metadata["qly"]     # every job the estimator ran
```

`run_facts` is what the device itself reported: the native circuit it ran,
which physical qubits it used, time on the QPU. A fact the device did not
publish is missing, not zero.

## Transpiling

Qly compiles for the device on its own side (IBM to the backend's ISA, Braket
through Braket's compiler, IonQ through its converter). So a backend's
`Target` is the gate set every Qly route reads, with no coupling map:

    h x y z s sdg t tdg sx sxdg rx ry rz cx cz swap ccx measure

`backend.run()` translates anything else into that set for you, so a plain
`QuantumCircuit` runs as is, and `transpile(qc, backend)` gives you the exact
circuit that will be sent (`backend.to_qasm(qc)` shows the OpenQASM). Layout and
routing on the chip are done by Qly per device; `job.provenance()[i]["run_facts"]`
shows what it chose.

Qly's device listing does not yet publish coupling maps, native gates or gate
timings. When it does (a `target` block per device), the backend builds its
Target from them and the transpiler places circuits itself; no code change on
your side.

## Bit order

Qly passes each provider's counts through as the provider returned them, and
providers disagree about which end of a bitstring is qubit 0. This package maps
them to Qiskit's order (highest classical bit leftmost) for the providers whose
convention is known:

| Qly provider | Device returns | Mapped by qiskit-qly |
|---|---|---|
| `ibm`, `clifft` | Qiskit order | as is |
| `aws`, `ionq`, `rigetti` | one character per measured qubit, lowest leftmost | yes |
| others (`azure`, `quantinuum`, `google`…) | not documented | refused |

For an unlisted provider, `run()` stops before anything is submitted and asks
for `bit_order="qiskit"` or `bit_order="qubit"`, because a backwards histogram
looks exactly like a right one. Check with a circuit that puts `x` on qubit 0
only, then set it with `backend.set_options(bit_order=...)`.

Devices that report per measured qubit (Braket) also can't read back a qubit
measured twice or a gate after a measurement; those circuits are refused before
anything is billed.

## Errors

`qly-sdk`'s errors come through unchanged (`InsufficientBalanceError`,
`CircuitError`, `AuthenticationError`…). This package adds `QlyBackendError`
for a circuit or option it can't send, `BitOrderError`, and `QlyJobError` when
a Qly job ends FAILED or CANCELLED (`.jobs` has the detail). Qly's API has no
cancel endpoint yet, so `job.cancel()` raises.

## Discovery

Qiskit itself has no plugin hook for backends, so `from qiskit_qly import
QlyProvider` is the way in. The package also registers `QlyProvider` under the
`qiskit.providers` entry point group, for tools that list installed providers:

```python
from importlib.metadata import entry_points
entry_points(group="qiskit.providers")["qly"].load()
```

## What has and has not been run

As of 2026-12-19 the test suite (32 tests, Qiskit 1.4 and 2.6) runs every path
in this package against a stand-in for Qly's `/api/v1` that executes circuits
on Qiskit's simulator and answers in each provider's bit order. Nothing has yet
been run against qly.app itself or on real hardware through this package.

## For agents

[`llms.txt`](llms.txt) is a short, plain description of this package for
language models and coding agents.

## License

MIT
