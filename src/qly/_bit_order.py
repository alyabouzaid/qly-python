"""Bit order of a counts key, per Qly provider.

Qly passes each provider's histogram through as the provider returned it, and
providers disagree about which end of the string is qubit 0. qBraid and
metriq-gym read counts in Qiskit's order, where the rightmost character is
classical bit 0. So every key is put into that order here, from a table kept in
step with ``bitOrderFor`` in the Qly app (src/lib/marginal-counts.ts).

A provider missing from the table is refused rather than guessed: a reversed
key gives a benchmark score that looks fine and is wrong.

This module needs nothing beyond the standard library, so it is tested even
where qBraid is not installed.
"""

from __future__ import annotations

from typing import Literal

BitOrder = Literal["q0-left", "q0-right"]

#: Which end of a Qly counts key is qubit 0, by Qly provider key.
PROVIDER_BIT_ORDER: dict[str, BitOrder] = {
    # Braket returns outcomes indexed by measured qubit, lowest first. Qly's
    # IQM, Rigetti, IonQ and AQT devices are reached through Braket.
    "aws": "q0-left",
    "rigetti": "q0-left",
    "ionq": "q0-left",
    # Qiskit's display order: c[n-1] first, c[0] last. Clifft's Lambda returns
    # Qiskit's get_counts() as is.
    "ibm": "q0-right",
    "clifft": "q0-right",
}


class UnknownBitOrderError(ValueError):
    """Raised for a provider whose bit order Qly has not confirmed."""


def bit_order_for(provider: str) -> BitOrder:
    try:
        return PROVIDER_BIT_ORDER[provider]
    except KeyError:
        known = ", ".join(sorted(PROVIDER_BIT_ORDER))
        raise UnknownBitOrderError(
            f"Qly has not confirmed which end of a counts key is qubit 0 for provider "
            f"{provider!r}, so its results can't be scored without risking reversed "
            f"bits. Providers with a known order: {known}."
        ) from None


def to_qiskit_order(counts: dict[str, int], provider: str) -> dict[str, int]:
    """Return ``counts`` keyed in Qiskit order (rightmost character is bit 0)."""
    if bit_order_for(provider) == "q0-right":
        return dict(counts)
    flipped: dict[str, int] = {}
    for key, n in counts.items():
        rev = key[::-1]
        flipped[rev] = flipped.get(rev, 0) + n
    return flipped
