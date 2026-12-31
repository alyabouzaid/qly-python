"""Qly as a qBraid provider, so qBraid tools such as metriq-gym can run on Qly.

    pip install "qly-sdk[metriq]"
    export QLY_API_KEY=qly_live_...
    mgym job dispatch wit.json -p qly -d clifft:clifft-sim

Device ids are ``provider:device`` as Qly lists them (``qly devices``). Every
circuit is a normal Qly job: billed to your balance and shown on the Jobs page.
"""

from __future__ import annotations

import sys

try:
    import qbraid  # noqa: F401
    import qiskit  # noqa: F401
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError(
        "The Qly qBraid provider needs qbraid and qiskit: pip install 'qly-sdk[metriq]'"
    ) from exc

from .device import QlyDevice
from .job import QlyJob
from .provider import QlyProvider

if "metriq_gym" in sys.modules:  # pragma: no cover - exercised by the metriq e2e test
    from . import _metriq  # noqa: F401

__all__ = ["QlyDevice", "QlyJob", "QlyProvider"]
