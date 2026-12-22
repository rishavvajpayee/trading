import asyncio
import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import String, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from bot_utils import utils  # noqa: E402
from database.config import Base, Bot, Trade, User  # noqa: E402


class FakeExchange:
    def fetch_ticker(self, ticker):
        return {"ask": 101, "bid": 99}

    def fetch_balance(self):
        return {"total": {"BTC": 2, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        return {"id": "1"}


class FakeWebsocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


@pytest.fixture()
def session_factory(monkeypatch):
    # The existing Trade.timestamp column is a DateTime that is written with a
    # string (out of scope); let SQLite store it so the save logic can be tested.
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
    bot = Bot(name="BTC/USDT", bot_ids="uid1", owner=user)
    s.add_all([user, bot])
    s.commit()
    s.close()
    monkeypatch.setattr(utils, "SessionLocal", factory)
    return factory


def _trades(factory):
    s = factory()
    try:
        return [(t.bot_id, t.buy_value, t.sell_value, t.pnl) for t in s.query(Trade)]
    finally:
        s.close()


def test_ac4_buy_saves_trade_row_directly_in_db(session_factory, monkeypatch):
    import requests

    def no_http(*args, **kwargs):
        raise AssertionError("bot must not send HTTP requests")

    monkeypatch.setattr(requests, "request", no_http)
    ws = FakeWebsocket()
    asyncio.run(utils.buy_function(1000, ws, "uid1", FakeExchange(), "BTC/USDT", 1000))
    rows = _trades(session_factory)
    assert len(rows) == 1
    assert rows[0][1] == 1000
    assert rows[0][2] is None
    assert any("BUY" in m for m in ws.messages)


def test_ac4_final_sell_saves_sell_value_and_pnl(session_factory):
    asyncio.run(
        utils.buy_function(
            1000, FakeWebsocket(), "uid1", FakeExchange(), "BTC/USDT", 1000
        )
    )
    ws = FakeWebsocket()
    done, total_pnl = asyncio.run(
        utils.sold(
            1000,  # response
            0,  # done_number_of_trades
            1,  # total_number_of_trades
            1000,  # initial_buy
            None,  # last_sell
            ws,
            "uid1",
            150,  # pt_buy
            None,  # pt_sell
            0,  # total_pnl
            FakeExchange(),
            "BTC/USDT",
            1000,
        )
    )
    assert done == 1
    rows = _trades(session_factory)
    assert len(rows) == 1
    # balance 2 * mid price 100 = 200 sell value, pnl = 200 - initial buy 1000
    assert rows[0][1] == 1000
    assert rows[0][2] == 200
    assert rows[0][3] == -800


def test_ac4_sell_not_saved_before_final_trade(session_factory):
    asyncio.run(
        utils.buy_function(
            1000, FakeWebsocket(), "uid1", FakeExchange(), "BTC/USDT", 1000
        )
    )
    asyncio.run(
        utils.sold(
            1000,
            0,
            5,
            1000,
            None,
            FakeWebsocket(),
            "uid1",
            150,
            None,
            0,
            FakeExchange(),
            "BTC/USDT",
            1000,
        )
    )
    assert _trades(session_factory)[0][2] is None


def test_ac4_db_failure_on_buy_is_logged_and_does_not_abort(monkeypatch, caplog):
    def broken_session():
        raise RuntimeError("db down")

    monkeypatch.setattr(utils, "SessionLocal", broken_session)
    ws = FakeWebsocket()
    with caplog.at_level("ERROR"):
        asyncio.run(
            utils.buy_function(1000, ws, "uid1", FakeExchange(), "BTC/USDT", 1000)
        )
    assert any("BUY" in m for m in ws.messages)
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_ac4_db_failure_on_final_sell_does_not_abort(monkeypatch, caplog):
    def broken_session():
        raise RuntimeError("db down")

    monkeypatch.setattr(utils, "SessionLocal", broken_session)
    ws = FakeWebsocket()
    with caplog.at_level("ERROR"):
        done, _ = asyncio.run(
            utils.sold(
                1000,
                0,
                1,
                1000,
                None,
                ws,
                "uid1",
                150,
                None,
                0,
                FakeExchange(),
                "BTC/USDT",
                1000,
            )
        )
    assert done == 1
    assert any("WITHDRAWED" in m for m in ws.messages)
    assert any(r.levelname == "ERROR" for r in caplog.records)


def test_ac4_shared_save_logic_buy_and_sell(session_factory):
    from database.trades import save_trade

    s = session_factory()
    save_trade(s, "uid1", buy_value=1000)
    save_trade(s, "uid1", sell_value=1100, pnl=100)
    s.close()
    assert _trades(session_factory)[0][1:] == (1000, 1100, 100)


def test_ac4_save_logic_without_values_raises(session_factory):
    from database.trades import save_trade

    s = session_factory()
    with pytest.raises(Exception, match="cannot find a valid sell_value or buy_value"):
        save_trade(s, "uid1")
    s.close()
