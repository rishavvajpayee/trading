import importlib
import os
import sys
import types
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import String, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

APP_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = APP_DIR.parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from database.config import Base, Bot, Trade, User  # noqa: E402


@pytest.fixture()
def import_main(monkeypatch):
    """Imports main with heavy or optional modules stubbed out."""
    model = types.ModuleType("database.model")

    class Database(BaseModel):
        bot_id: str
        buy_value: float = None
        sell_value: float = None
        pnl: float = None

    class Simple(BaseModel):
        pass

    for name in ("BotModel", "UserLogin", "UserCreate", "Verify"):
        setattr(model, name, type(name, (Simple,), {}))
    model.Database = Database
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


def test_ac6_literal_secret_gone_from_source():
    assert "12345" not in (APP_DIR / "main.py").read_text()


def test_ac6_env_example_documents_variable():
    text = (APP_DIR / ".env.example").read_text()
    assert "SESSION_SECRET_KEY" in text


@pytest.fixture()
def session_factory(monkeypatch):
    monkeypatch.setattr(Trade.__table__.c.timestamp, "type", String())
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    s = factory()
    user = User(email="a@b.c", username="a")
    s.add_all([user, Bot(name="BTC/USDT", bot_ids="uid1", owner=user)])
    s.commit()
    s.close()
    return factory


def test_ac4_database_endpoint_keeps_route(monkeypatch, import_main):
    monkeypatch.setenv("SESSION_SECRET_KEY", "k")
    main = import_main()
    routes = [
        r for r in main.app.routes if getattr(r, "path", None) == "/database"
    ]
    assert routes
    assert "POST" in routes[0].methods


def test_ac4_database_endpoint_saves_buy_and_sell(
    monkeypatch, import_main, session_factory
):
    monkeypatch.setenv("SESSION_SECRET_KEY", "k")
    main = import_main()
    db = session_factory()
    main.database(main.Database(bot_id="uid1", buy_value=1000), None, db)
    main.database(
        main.Database(bot_id="uid1", sell_value=1100, pnl=100), None, db
    )
    db.close()
    s = session_factory()
    trades = s.query(Trade).all()
    assert len(trades) == 1
    assert (trades[0].buy_value, trades[0].sell_value, trades[0].pnl) == (
        1000,
        1100,
        100,
    )
    s.close()


def test_ac4_database_endpoint_buy_failure_is_swallowed(monkeypatch, import_main):
    monkeypatch.setenv("SESSION_SECRET_KEY", "k")
    main = import_main()

    class BrokenDb:
        def query(self, *a, **k):
            raise RuntimeError("db down")

    main.database(main.Database(bot_id="uid1", buy_value=1000), None, BrokenDb())


def test_ac4_database_endpoint_sell_failure_raises(monkeypatch, import_main):
    monkeypatch.setenv("SESSION_SECRET_KEY", "k")
    main = import_main()

    class BrokenDb:
        def query(self, *a, **k):
            raise RuntimeError("db down")

    with pytest.raises(Exception):
        main.database(
            main.Database(bot_id="uid1", sell_value=1, pnl=1), None, BrokenDb()
        )


def test_ac8_adhoc_script_removed_and_suite_present():
    assert not (APP_DIR / "exchange_config" / "test.py").exists()
    names = {p.name for p in (APP_DIR / "tests").glob("test_*.py")}
    assert names, "pytest suite missing"
    assert (APP_DIR / "pytest.ini").exists()


def test_ac8_pytest_runs_as_local_precommit_hook():
    text = (REPO_DIR / ".pre-commit-config.yaml").read_text()
    assert "repo: local" in text
    assert "pytest" in text
    # existing hooks kept
    assert "id: black" in text and "id: check-docstring-first" in text
    import yaml

    config = yaml.safe_load(text)
    local = [r for r in config["repos"] if r["repo"] == "local"]
    assert local
    hooks = [h for r in local for h in r["hooks"]]
    assert any("pytest" in h["entry"] and h["pass_filenames"] is False for h in hooks)
