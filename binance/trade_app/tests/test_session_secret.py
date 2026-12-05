import importlib
import sys
import types

import pytest


@pytest.fixture(autouse=True)
def stub_heavy_modules(monkeypatch):
    ml_api = types.ModuleType("machine_learning.ml_api")

    async def vivek_api():
        return None

    ml_api.vivek_api = vivek_api
    monkeypatch.setitem(sys.modules, "machine_learning.ml_api", ml_api)
    import pydantic.networks

    # email-validator may not be installed; the models only need to import
    monkeypatch.setattr(
        pydantic.networks, "import_email_validator", lambda: None, raising=False
    )
    monkeypatch.delitem(sys.modules, "main", raising=False)
    yield
    sys.modules.pop("main", None)


def test_secret_comes_from_env(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET_KEY", "my-secret")
    main = importlib.import_module("main")
    options = [m for m in main.app.user_middleware if "Session" in m.cls.__name__]
    assert len(options) == 1
    kwargs = getattr(options[0], "kwargs", None) or options[0].options
    assert kwargs["secret_key"] == "my-secret"


def test_missing_secret_fails(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    with pytest.raises(RuntimeError, match="SESSION_SECRET_KEY"):
        importlib.import_module("main")
