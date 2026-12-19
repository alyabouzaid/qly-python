"""Errors raised by qiskit-qly itself (qly-sdk errors pass through unchanged)."""

from __future__ import annotations

from qiskit.exceptions import QiskitError


class QlyBackendError(QiskitError):
    """A circuit or option this plugin cannot send to Qly as asked."""


class BitOrderError(QlyBackendError):
    """Qly returned counts whose bit order this plugin cannot map safely.

    Qly passes each provider's own counts through without reordering them, so
    the plugin maps them to Qiskit's order itself. When it does not know a
    provider's convention, or a key does not have the width it expects, it
    stops rather than hand back counts that might be backwards.
    """
