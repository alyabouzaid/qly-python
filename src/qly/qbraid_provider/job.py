"""A Qly job as a qBraid ``QuantumJob``."""

from __future__ import annotations

import time
from typing import Any

from qbraid.runtime import GateModelResultData, JobStatus, QuantumDevice, QuantumJob, Result

from .._bit_order import to_qiskit_order
from ..client import Qly
from ..models import Job

_STATUS = {
    "QUEUED": JobStatus.QUEUED,
    "PENDING": JobStatus.QUEUED,
    "SUBMITTED": JobStatus.QUEUED,
    "INITIALIZING": JobStatus.INITIALIZING,
    "VALIDATING": JobStatus.VALIDATING,
    "RUNNING": JobStatus.RUNNING,
    "COMPLETED": JobStatus.COMPLETED,
    "DONE": JobStatus.COMPLETED,
    "FAILED": JobStatus.FAILED,
    "ERROR": JobStatus.FAILED,
    "CANCELLED": JobStatus.CANCELLED,
    "CANCELED": JobStatus.CANCELLED,
    "CANCELLING": JobStatus.CANCELLING,
}


class QlyJob(QuantumJob):
    """A job on Qly, looked up by id.

    metriq-gym re-creates jobs from their ids when it polls, through
    ``qbraid.runtime.load_job(job_id, provider="qly", ...)``. That path passes
    only the id and benchmark data, so the client is built from ``QLY_API_KEY``
    and the provider is read from the job itself.
    """

    def __init__(
        self,
        job_id: str,
        *,
        device: QuantumDevice | None = None,
        client: Qly | None = None,
        qly_provider: str | None = None,
        snapshot: Job | None = None,
        **_: Any,
    ) -> None:
        super().__init__(job_id, device)
        self._client = client or Qly()
        self._qly_provider = qly_provider
        self._snapshot = snapshot

    def _refresh(self) -> Job:
        if self._snapshot is None or not self._snapshot.done:
            self._snapshot = self._client.get_job(str(self.id))
        return self._snapshot

    @property
    def qly_job(self) -> Job:
        return self._refresh()

    def status(self) -> JobStatus:
        return _STATUS.get(self._refresh().status.upper(), JobStatus.UNKNOWN)

    def cancel(self) -> None:
        raise NotImplementedError("Cancel the job from the Jobs page on qly.app.")

    def result(self, *, poll_interval: float = 2.0, timeout: float = 3600.0) -> Result:
        deadline = time.monotonic() + timeout
        job = self._refresh()
        while not job.done:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Qly job {self.id} still {job.status} after {timeout:.0f}s.")
            time.sleep(poll_interval)
            job = self._refresh()

        provider = self._qly_provider or job.provider or ""
        counts = job.counts if job.succeeded else None
        return Result(
            device_id=self._device.id if self._device else f"{provider}:{job.device}",
            job_id=str(self.id),
            success=job.succeeded and counts is not None,
            data=GateModelResultData(
                measurement_counts=to_qiskit_order(counts, provider) if counts else None
            ),
        )

    def execution_time_s(self) -> float | None:
        """Seconds on the device itself, when the provider reported it."""
        ms = self._refresh().run_facts.execution_ms
        return ms / 1000.0 if ms is not None else None
