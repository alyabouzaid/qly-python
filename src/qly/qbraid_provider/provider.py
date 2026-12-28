"""Qly as a qBraid ``QuantumProvider``."""

from __future__ import annotations

from typing import Any

from qbraid.runtime import QuantumDevice, QuantumProvider
from qbraid.runtime.exceptions import ResourceNotFoundError

from ..client import Qly
from ..models import Device
from .device import QlyDevice, device_id_for

#: Qly providers whose devices are not gate-model machines (annealing, photonic,
#: analog). metriq-gym's benchmarks are all gate-model circuits.
NON_GATE_PROVIDERS = frozenset({"dwave", "xanadu", "quera"})


class QlyProvider(QuantumProvider):
    """Every gate-model device on the Qly account, behind one ``QLY_API_KEY``.

        from qbraid.runtime import load_provider
        provider = load_provider("qly")
        device = provider.get_device("clifft:clifft-sim")
    """

    def __init__(self, api_key: str | None = None, **client_kwargs: Any) -> None:
        super().__init__()
        self.client = Qly(api_key, **client_kwargs)

    def _qly_devices(self) -> list[Device]:
        return [d for d in self.client.devices() if d.provider not in NON_GATE_PROVIDERS]

    def get_devices(self, **kwargs: Any) -> list[QuantumDevice]:
        return [QlyDevice(d, provider=self) for d in self._qly_devices()]

    def get_device(self, device_id: str) -> QlyDevice:
        devices = self._qly_devices()
        exact = [d for d in devices if device_id_for(d) == device_id]
        if not exact:
            # A bare device id is fine when only one provider has it.
            exact = [d for d in devices if d.id == device_id]
        if len(exact) == 1:
            return QlyDevice(exact[0], provider=self)
        if len(exact) > 1:
            options = ", ".join(device_id_for(d) for d in exact)
            raise ResourceNotFoundError(
                f"More than one Qly provider has a device {device_id!r}: {options}. "
                "Name it as provider:device."
            )
        raise ResourceNotFoundError(
            f"No Qly device {device_id!r} on this account. Available: "
            + ", ".join(device_id_for(d) for d in devices)
        )
