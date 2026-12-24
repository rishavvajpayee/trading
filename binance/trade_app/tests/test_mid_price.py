"""Tests for the shared mid-price helper"""
import asyncio

from bot_utils import utils


class FakeExchange:
    """Fake exchange counting fetch_ticker calls"""

    def __init__(self, ask=102, bid=100):
        self.ask = ask
        self.bid = bid
        self.calls = 0

    def fetch_ticker(self, ticker):
        self.calls += 1
        return {"ask": self.ask, "bid": self.bid}


def test_mid_price_single_call():
    ex = FakeExchange()
    assert asyncio.run(utils.get_mid_price(ex, "BTC/USDT")) == 101.0
    assert ex.calls == 1


def test_fetch_curr_price_and_get_price_agree():
    ex = FakeExchange()
    assert asyncio.run(utils.fetch_curr_price(ex, "BTC/USDT")) == 101.0
    amount, returned = asyncio.run(utils.get_price(ex, "BTC/USDT", 202))
    assert amount == 2.0
    assert returned is ex
    assert ex.calls == 2
