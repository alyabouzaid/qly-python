"""A Qiskit job made of one Qly job per circuit."""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from qiskit import QuantumCircuit
from qiskit.providers import JobStatus, JobV1
from qiskit.result import Result

from qly import Job as QlyAPIJob

from .counts import to_qiskit_counts
from .exceptions import QlyBackendError

if TYPE_CHECKING:  # pragma: no cover
    from .backend import QlyBackend

_STATUS = {
    "PENDING": JobStatus.QUEUED,
    "QUEUED": JobStatus.QUEUED,
    "INITIALIZING": JobStatus.INITIALIZING,
    "VALIDATING": JobStatus.VALIDATING,
    "CREATED": JobStatus.QUEUED,
    "RUNNING": JobStatus.RUNNING,
    "COMPLETED": JobStatus.DONE,
    "DONE": JobStatus.DONE,
    "CANCELLED": JobStatus.CANCELLED,
    "CANCELED": JobStatus.CANCELLED,
    "CANCELLING": JobStatus.RUNNING,
    "FAILED": JobStatus.ERROR,
    "ERROR": JobStatus.ERROR,
}


class QlyJobError(QlyBackendError):
    """One or more of the Qly jobs behind a Qiskit job did not complete."""

    def __init__(self, message: str, jobs: List[QlyAPIJob]) -> None:
        super().__init__(message)
        self.jobs = jobs


def provenance(job: QlyAPIJob) -> Dict[str, Any]:
    """What Qly recorded about one run: where it went, what it cost, what ran."""
    raw = job.raw
    return {
        "qly_job_id": job.id,
        "provider": job.provider,
        "device": job.device,
        "device_name": raw.get("device_name"),
        "status": job.status,
        "shots": job.shots,
        "cost_cents": job.cost_cents,
        "estimated_cost_cents": raw.get("estimated_cost_cents"),
        "created_at": job.created_at,
        "completed_at": raw.get("completed_at"),
        "qasm": job.qasm,
        "routing": raw.get("routing"),
        "run_facts": raw.get("run_facts"),
        "error": job.error,
    }


class QlyJob(JobV1):
    """Returned by :meth:`QlyBackend.run`. Each circuit is its own Qly job."""

    def __init__(
        self,
        backend: "QlyBackend",
        jobs: List[QlyAPIJob],
        circuits: List[QuantumCircuit],
        bit_order: str,
        shots: int,
        poll_interval: float = 2.0,
        timeout: float = 600.0,
    ) -> None:
        job_id = jobs[0].id if len(jobs) == 1 else f"qly-batch-{uuid.uuid4().hex[:12]}"
        super().__init__(backend, job_id)
        self._jobs = jobs
        self._circuits = circuits
        self._bit_order = bit_order
        self._shots = shots
        self._poll_interval = poll_interval
        self._timeout = timeout

    @property
    def qly_job_ids(self) -> List[str]:
        return [j.id for j in self._jobs]

    @property
    def qly_jobs(self) -> List[QlyAPIJob]:
        return list(self._jobs)

    def submit(self) -> None:
        raise QlyBackendError("QlyJob is submitted by QlyBackend.run(); there is nothing to submit.")

    def cancel(self) -> None:
        raise QlyBackendError("Qly's API has no way to cancel a job yet.")

    def _refresh(self) -> None:
        client = self._backend.client
        self._jobs = [j if j.done else client.get_job(j) for j in self._jobs]

    def status(self) -> JobStatus:
        self._refresh()
        states = [_STATUS.get(j.status.upper(), JobStatus.QUEUED) for j in self._jobs]
        for s in (JobStatus.ERROR, JobStatus.CANCELLED):
            if s in states:
                return s
        if all(s == JobStatus.DONE for s in states):
            return JobStatus.DONE
        if JobStatus.RUNNING in states:
            return JobStatus.RUNNING
        return JobStatus.QUEUED

    def wait(self, timeout: Optional[float] = None) -> List[QlyAPIJob]:
        client = self._backend.client
        limit = self._timeout if timeout is None else timeout
        deadline = time.monotonic() + limit
        done = []
        for j in self._jobs:
            left = max(deadline - time.monotonic(), 0.0)
            done.append(
                client.wait(j, poll_interval=self._poll_interval, timeout=left, raise_on_failure=False)
            )
        self._jobs = done
        return done

    def provenance(self) -> List[Dict[str, Any]]:
        """One record per circuit: Qly job id, device, cost, the QASM sent, run facts."""
        return [provenance(j) for j in self._jobs]

    def qiskit_counts(self, timeout: Optional[float] = None) -> List[Dict[str, int]]:
        """Counts per circuit over all its clbits, highest clbit leftmost, no spaces."""
        jobs = self.wait(timeout)
        bad = [j for j in jobs if not j.succeeded]
        if bad:
            detail = "; ".join(f"{j.id}: {j.status} {j.error or ''}".strip() for j in bad)
            raise QlyJobError(f"{len(bad)} of {len(jobs)} Qly jobs did not complete: {detail}", bad)
        out = []
        for circ, j in zip(self._circuits, jobs):
            if j.counts is None:
                raise QlyJobError(f"Qly job {j.id} finished without counts.", [j])
            out.append(to_qiskit_counts(j.counts, circ, self._bit_order))
        return out

    def result(self, timeout: Optional[float] = None) -> Result:
        all_counts = self.qiskit_counts(timeout)
        experiments = []
        for circ, j, counts in zip(self._circuits, self._jobs, all_counts):
            n = circ.num_clbits
            hex_counts = {hex(int(k, 2)) if k else "0x0": v for k, v in counts.items()}
            experiments.append(
                {
                    "shots": sum(counts.values()),
                    "success": True,
                    "data": {"counts": hex_counts},
                    "header": {
                        "name": circ.name,
                        "creg_sizes": [[r.name, r.size] for r in circ.cregs],
                        "memory_slots": n,
                        "metadata": circ.metadata or {},
                    },
                    "status": j.status,
                    "qly": provenance(j),
                }
            )
        return Result.from_dict(
            {
                "backend_name": self._backend.name,
                "backend_version": self._backend.backend_version,
                "qobj_id": "",
                "job_id": self.job_id(),
                "success": True,
                "results": experiments,
            }
        )
