import pytest
import respx
from fakes import FakeWeb
from helpers import NOW, cfg
from nowcast.config import Settings
from nowcast.service import NowcastService
from nowcast.store import Store


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def web():
    fake = FakeWeb()
    with respx.mock(assert_all_called=False) as router:
        router.route().mock(side_effect=fake.handle)
        yield fake


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_service(tmp_path, web, clock):
    made = []

    def build(**settings) -> NowcastService:
        s = Settings(db_path=tmp_path / "n.db", ollama_models=[], **settings)
        svc = NowcastService(s, Store(s.db_path), cfg(), clock=clock)
        made.append(svc)
        return svc

    yield build
    for svc in made:
        svc.store.close()


@pytest.fixture
def svc(make_service):
    return make_service()
