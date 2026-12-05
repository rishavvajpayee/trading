import importlib
import os
import re
import sys
import types
from pathlib import Path

import pytest
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = APP_DIR.parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")


@pytest.fixture()
def import_main(monkeypatch):
    """Imports main with heavy or optional modules stubbed out."""
    model = types.ModuleType("database.model")

    class Simple(BaseModel):
        pass

    for name in ("BotModel", "UserLogin", "UserCreate", "Verify", "Database"):
        setattr(model, name, type(name, (Simple,), {}))
    monkeypatch.setitem(sys.modules, "database.model", model)

    ml_api = types.ModuleType("machine_learning.ml_api")

    async def vivek_api():
        return None

    ml_api.vivek_api = vivek_api
    monkeypatch.setitem(sys.modules, "machine_learning.ml_api", ml_api)

    # keep a local .env file from supplying the secret
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)

    def _import():
        sys.modules.pop("main", None)
        return importlib.import_module("main")

    yield _import
    sys.modules.pop("main", None)


def _session_kwargs(app):
    found = [m for m in app.user_middleware if "Session" in m.cls.__name__]
    assert len(found) == 1
    return getattr(found[0], "kwargs", None) or found[0].options


def test_ac6_secret_comes_from_environment(monkeypatch, import_main):
    monkeypatch.setenv("SESSION_SECRET_KEY", "from-env-value")
    main = import_main()
    assert _session_kwargs(main.app)["secret_key"] == "from-env-value"


def test_ac6_missing_secret_fails_at_startup_with_clear_error(
    monkeypatch, import_main
):
    monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)
    with pytest.raises(Exception, match="SESSION_SECRET_KEY"):
        import_main()


def test_ac6_empty_secret_fails_at_startup(monkeypatch, import_main):
    monkeypatch.setenv("SESSION_SECRET_KEY", "")
    with pytest.raises(Exception, match="SESSION_SECRET_KEY"):
        import_main()


def test_ac6_literal_secret_gone_from_source():
    assert "12345" not in (APP_DIR / "main.py").read_text()


def test_ac6_env_example_documents_variable():
    text = (APP_DIR / ".env.example").read_text()
    assert "SESSION_SECRET_KEY" in text


def test_ac8_adhoc_script_removed_and_suite_present():
    assert not (APP_DIR / "exchange_config" / "test.py").exists()
    names = {p.name for p in (APP_DIR / "tests").glob("test_*.py")}
    assert names, "pytest suite missing"
    assert (APP_DIR / "pytest.ini").exists()


def test_ac8_pytest_runs_as_local_precommit_hook():
    text = (REPO_DIR / ".pre-commit-config.yaml").read_text()
    assert re.search(r"^\s*-\s*repo:\s*local\s*$", text, re.M)
    assert re.search(r"^\s*entry:.*python -m pytest", text, re.M)
    # existing hooks are kept
    assert "id: black" in text and "id: check-docstring-first" in text
    assert "id: name-tests-test" in text
