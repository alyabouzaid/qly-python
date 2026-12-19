"""qiskit-qly: run Qiskit circuits on Qly.

    from qiskit_qly import QlyProvider
    backend = QlyProvider().get_backend("clifft-sim")
    counts = backend.run(circuit, shots=1000).result().get_counts()
"""

from .backend import QlyBackend
from .counts import PROVIDER_BIT_ORDER
from .exceptions import BitOrderError, QlyBackendError
from .job import QlyJob, QlyJobError
from .primitives import QlyEstimatorV2, QlySamplerV2
from .provider import QlyProvider
from .target import PORTABLE_GATES, portable_target
from .version import __version__

__all__ = [
    "QlyProvider",
    "QlyBackend",
    "QlyJob",
    "QlySamplerV2",
    "QlyEstimatorV2",
    "QlyBackendError",
    "QlyJobError",
    "BitOrderError",
    "PORTABLE_GATES",
    "PROVIDER_BIT_ORDER",
    "portable_target",
    "__version__",
]
