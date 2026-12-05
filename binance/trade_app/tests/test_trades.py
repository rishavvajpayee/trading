from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.config import Base, Bot, Trade, User
from database.trades import save_trade


class _FakeNow:
    def strftime(self, fmt):
        # SQLite's DateTime column only accepts datetime objects
        return datetime(2024, 1, 2, 3, 4, 5)


class _FakeDatetime:
    @staticmethod
    def now():
        return _FakeNow()


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    monkeypatch.setattr("database.trades.datetime", _FakeDatetime)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    user = User(email="a@b.c", username="a")
    bot = Bot(name="BTC/USDT", bot_ids="uid1", owner=user)
    session.add_all([user, bot])
    session.commit()
    yield session
    session.close()


def test_buy_adds_trade(db):
    save_trade(db, "uid1", buy_value=1000)
    trades = db.query(Trade).all()
    assert len(trades) == 1
    assert trades[0].buy_value == 1000


def test_sell_updates_trade(db):
    save_trade(db, "uid1", buy_value=1000)
    save_trade(db, "uid1", sell_value=1100, pnl=100)
    trade = db.query(Trade).one()
    assert trade.sell_value == 1100
    assert trade.pnl == 100


def test_neither_value_raises(db):
    with pytest.raises(Exception, match="cannot find a valid"):
        save_trade(db, "uid1")
