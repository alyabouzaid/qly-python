import pytest
import responses
from fake_qly import BASE, FakeQly

from qiskit_qly import QlyProvider
from qly import Qly


@pytest.fixture
def fake():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield FakeQly(rsps)


@pytest.fixture
def provider(fake):
    return QlyProvider(client=Qly(api_key="qly_live_test", base_url=BASE))


@pytest.fixture
def backend_for(provider):
    def get(name, qly_provider=None):
        b = provider.get_backend(name, provider=qly_provider)
        b.set_options(poll_interval=0.0)
        return b
    return get
