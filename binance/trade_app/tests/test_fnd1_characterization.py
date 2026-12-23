"""Characterization tests: behaviour that FND-1 must not change"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot_utils import utils  # noqa: E402
from exchange_config import exchange as exchange_mod  # noqa: E402


class FakeExchange:
    def fetch_balance(self):
        return {"total": {"BTC": 2, "USDT": 0, "ETH": 3}}


def test_check_margins():
    assert asyncio.run(utils.check(None, stop_loss=1, buy=1000, profit=2)) == (
        990,
        1020,
    )


def test_check_defaults():
    sl, pm = asyncio.run(utils.check(None))
    assert abs(sl - (1023 - 1.023)) < 1e-9
    assert abs(pm - (1023 + 2.046)) < 1e-9


def test_per_trade_calc():
    assert asyncio.run(utils.per_trade_calc(pt_buy=100, pt_sell=130)) == 30


def test_fetch_balance_skips_zero_and_filters_coin():
    ex = FakeExchange()
    assert asyncio.run(exchange_mod.fetch_balance(ex)) == {"BTC": 2, "ETH": 3}
    assert asyncio.run(exchange_mod.fetch_balance(ex, coin="ETH")) == {"ETH": 3}


def test_getbalance_returns_base_coin_amount():
    assert asyncio.run(utils.getbalance(FakeExchange(), "BTC/USDT")) == 2
