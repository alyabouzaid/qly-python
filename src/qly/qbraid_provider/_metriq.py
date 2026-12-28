"""What metriq-gym needs to know about Qly devices and jobs.

metriq-gym looks up a device's version, connectivity and a job's execution time
through functions it dispatches on the device or job type. This module adds
Qly's types to them. It is imported only when metriq-gym is already loaded, so
plain qBraid use never pulls metriq-gym in.
"""

from __future__ import annotations

import rustworkx as rx
from metriq_gym.qplatform import device as mg_device
from metriq_gym.qplatform import job as mg_job

from ..version import __version__
from .device import QlyDevice
from .job import QlyJob


@mg_device.version.register
def _version(device: QlyDevice) -> str:
    return f"qly-sdk {__version__}"


@mg_device.connectivity_graph.register
def _connectivity(device: QlyDevice) -> rx.PyGraph:
    # Qly's device list does not carry coupling maps yet. Simulators and
    # trapped-ion machines are all-to-all; for the rest, saying so would be a
    # guess, so benchmarks that need the graph (BSEQ, EPLG) are refused.
    if device.qly_device.is_simulator or device.qly_provider in {"ionq", "quantinuum"}:
        num_qubits = device.num_qubits
        if isinstance(num_qubits, int):
            return rx.generators.complete_graph(num_qubits)
    raise NotImplementedError(
        f"Qly does not publish the connectivity of {device.id} yet, so benchmarks "
        "that need a coupling map can't run on it."
    )


@mg_job.execution_time.register
def _execution_time(job: QlyJob) -> float:
    seconds = job.execution_time_s()
    if seconds is None:
        raise ValueError("Execution time not available")
    return seconds
