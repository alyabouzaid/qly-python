"""Bell pair on a free Qly simulator, then (opt-in) priced on real hardware.

    export QLY_API_KEY=qly_live_...
    python examples/bell.py                 # free simulator only
    python examples/bell.py --price DEVICE  # also show what DEVICE would charge
"""

import sys

from qiskit import QuantumCircuit

from qiskit_qly import QlyProvider, QlySamplerV2

qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])

provider = QlyProvider()
sim = provider.get_backend("clifft-sim")
sim.set_options(poll_interval=1.0)

job = sim.run(qc, shots=1000)
print("backend.run:", job.result().get_counts(), "qly job", job.qly_job_ids[0])

res = QlySamplerV2(sim).run([qc], shots=1000).result()
print("SamplerV2:  ", res[0].data.c.get_counts())

if "--price" in sys.argv:
    device = sys.argv[sys.argv.index("--price") + 1]
    est = provider.get_backend(device).estimate(qc, shots=100)
    print(f"{device}: 100 shots would cost", est.cost_formatted or est.cost_range_cents, "-", est.note or "")
