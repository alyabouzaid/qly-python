"""QlyProvider: the devices your Qly key can reach, as Qiskit backends."""

from __future__ import annotations

from typing import Any, List, Optional

from qly import Qly

from .backend import QlyBackend
from .exceptions import QlyBackendError

#: Listed by Qly but not gate-model circuits in OpenQASM 2 (annealing, photonic, analog).
_NOT_GATE_MODEL = {"dwave", "xanadu", "quera"}


class QlyProvider:
    """Entry point to Qly from Qiskit.

    >>> from qiskit_qly import QlyProvider
    >>> backend = QlyProvider().get_backend("clifft-sim")

    The key comes from ``api_key=`` or the ``QLY_API_KEY`` environment variable,
    exactly as for ``qly.Qly``. Jobs are billed to that key's Qly balance.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        client: Optional[Qly] = None,
    ) -> None:
        self.client = client or Qly(api_key=api_key, base_url=base_url)
        self._backends: Optional[List[QlyBackend]] = None

    def _load(self, refresh: bool = False) -> List[QlyBackend]:
        if self._backends is None or refresh:
            self._backends = [
                QlyBackend(self.client, d, provider=self)
                for d in self.client.devices()
                if d.provider not in _NOT_GATE_MODEL and d.qubits >= 1
            ]
        return self._backends

    def backends(
        self,
        name: Optional[str] = None,
        *,
        provider: Optional[str] = None,
        simulator: Optional[bool] = None,
        online: Optional[bool] = None,
        refresh: bool = False,
        **_: Any,
    ) -> List[QlyBackend]:
        """Backends matching every filter given. ``provider`` is Qly's key (``"ibm"``, ``"aws"``…)."""
        out = self._load(refresh)
        if name is not None:
            out = [b for b in out if name in (b.name, b.device.name)]
        if provider is not None:
            out = [b for b in out if b.qly_provider == provider]
        if simulator is not None:
            out = [b for b in out if b.is_simulator == simulator]
        if online is not None:
            out = [b for b in out if (b.device.status == "online") == online]
        return out

    def get_backend(self, name: str, *, provider: Optional[str] = None) -> QlyBackend:
        """The one backend whose device id (or display name) is ``name``."""
        found = self.backends(name, provider=provider)
        if not found:
            raise QlyBackendError(
                f"No Qly device named {name!r}"
                + (f" from provider {provider!r}" if provider else "")
                + ". QlyProvider().backends() lists what your key can reach."
            )
        if len(found) > 1:
            opts = ", ".join(sorted(b.qly_provider for b in found))
            raise QlyBackendError(f"{name!r} is offered by several providers ({opts}); pass provider=.")
        return found[0]

    def __repr__(self) -> str:
        return f"<QlyProvider {self.client.base_url}>"
