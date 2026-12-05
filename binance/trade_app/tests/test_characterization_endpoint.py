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
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from database.config import Base, Bot, Trade, User  # noqa: E402


class FakeRequest:
    session = {}


@pytest.fixture()
def main(monkeypatch):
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
    monkeypatch.setenv("SESSION_SECRET_KEY", "k")
    sys.modules.pop("main", None)
    module = importlib.import_module("main")
    yield module
    sys.modules.pop("main", None)


@pytest.fixture()
def session_factory(monkeypatch):
    # Trade.timestamp is a DateTime written with a string (out of scope);
    # let SQLite store it so the endpoint logic can be exercised.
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


class CommitFailsDb:
    """Wraps a real session but fails on commit."""

    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        return getattr(self._db, name)

    def commit(self):
        raise RuntimeError("db down")


def test_database_endpoint_keeps_post_route(main):
    routes = [r for r in main.app.routes if getattr(r, "path", None) == "/database"]
    assert routes
    assert "POST" in routes[0].methods


def test_database_endpoint_saves_buy_then_sell(main, session_factory):
    db = session_factory()
    main.database(main.Database(bot_id="uid1", buy_value=1000), FakeRequest(), db)
    main.database(
        main.Database(bot_id="uid1", sell_value=1100, pnl=100), FakeRequest(), db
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


def test_database_endpoint_buy_save_failure_is_swallowed(main, session_factory):
    db = CommitFailsDb(session_factory())
    main.database(main.Database(bot_id="uid1", buy_value=1000), FakeRequest(), db)


def test_database_endpoint_sell_without_trade_raises(main, session_factory):
    db = session_factory()
    with pytest.raises(Exception):
        main.database(
            main.Database(bot_id="uid1", sell_value=1, pnl=1), FakeRequest(), db
        )
    db.close()
