"""SamplerV2 and EstimatorV2 that run on a Qly backend."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import numpy as np
from qiskit.primitives import (
    BackendEstimatorV2,
    BaseSamplerV2,
    BitArray,
    DataBin,
    PrimitiveJob,
    PrimitiveResult,
    SamplerPubResult,
)
from qiskit.primitives.containers.sampler_pub import SamplerPub, SamplerPubLike

from .backend import QlyBackend
from .counts import split_registers
from .job import QlyJob, provenance


class QlySamplerV2(BaseSamplerV2):
    """Qiskit's SamplerV2 interface on a Qly device.

    Each parameter set of each pub is one Qly job. Results are BitArrays per
    classical register, built from Qly's counts (Qly returns counts, not
    per-shot memory, so shot order within a BitArray is not the device's).
    ``result[i].metadata["qly"]`` lists the Qly jobs behind pub ``i``: job ids,
    device, cost, the QASM sent and what the device reported.
    """

    def __init__(self, backend: QlyBackend, *, default_shots: int = 1024) -> None:
        self._backend = backend
        self._default_shots = default_shots

    @property
    def backend(self) -> QlyBackend:
        return self._backend

    def run(
        self, pubs: Iterable[SamplerPubLike], *, shots: Optional[int] = None
    ) -> PrimitiveJob[PrimitiveResult[SamplerPubResult]]:
        if shots is None:
            shots = self._default_shots
        coerced = [SamplerPub.coerce(pub, shots) for pub in pubs]
        for pub in coerced:
            pub.validate()
        job = PrimitiveJob(self._run, coerced)
        job._submit()
        return job

    def _run(self, pubs: List[SamplerPub]) -> PrimitiveResult[SamplerPubResult]:
        # Submit everything first, then wait: queue time overlaps across pubs.
        submitted = []
        for pub in pubs:
            bound = np.asarray(pub.parameter_values.bind_all(pub.circuit), dtype=object)
            flat = list(bound.reshape(-1)) if bound.shape else [bound.item()]
            submitted.append((pub, self._backend.run(flat, shots=pub.shots)))
        return PrimitiveResult(
            [self._postprocess(pub, job) for pub, job in submitted],
            metadata={"version": 2},
        )

    @staticmethod
    def _postprocess(pub: SamplerPub, job: QlyJob) -> SamplerPubResult:
        counts = job.qiskit_counts()
        per_reg: Dict[str, List[Dict[str, int]]] = {c.name: [] for c in pub.circuit.cregs}
        for c in counts:
            for name, reg_counts in split_registers(c, pub.circuit).items():
                per_reg[name].append(reg_counts)
        arrays: Dict[str, Any] = {}
        for creg in pub.circuit.cregs:
            ba = BitArray.from_counts(per_reg[creg.name], num_bits=creg.size)
            arrays[creg.name] = ba.reshape(pub.shape)
        return SamplerPubResult(
            DataBin(**arrays, shape=pub.shape),
            metadata={
                "shots": pub.shots,
                "circuit_metadata": pub.circuit.metadata,
                "qly": job.provenance(),
            },
        )


class QlyEstimatorV2(BackendEstimatorV2):
    """Qiskit's EstimatorV2 interface on a Qly device.

    Expectation values are estimated from counts: each group of commuting
    Paulis is measured in its own basis, which is one Qly job per group per
    parameter set. On hardware that is one task fee per job, so group size and
    ``default_precision`` (shots = 1/precision²) set the cost.
    ``result.metadata["qly"]`` lists every Qly job the run caused.
    """

    def __init__(self, backend: QlyBackend, *, options: Optional[dict] = None) -> None:
        super().__init__(backend=backend, options=options)

    def _run(self, pubs: list) -> PrimitiveResult:
        tls = self._backend._tls  # type: ignore[attr-defined]
        tls.recorder = []
        try:
            result = super()._run(pubs)
            jobs: List[QlyJob] = tls.recorder
        finally:
            tls.recorder = None
        result.metadata["qly"] = [provenance(j) for job in jobs for j in job.qly_jobs]
        return result
