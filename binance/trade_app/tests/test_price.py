import asyncio
import threading

from bot_utils.utils import fetch_curr_price, get_mid_price, get_price


class FakeExchange:
    def __init__(self):
        self.calls = 0
        self.thread_ids = []

    def fetch_ticker(self, ticker):
        self.calls += 1
        self.thread_ids.append(threading.get_ident())
        return {"ask": 101, "bid": 99}


def test_mid_price_single_call():
    ex = FakeExchange()
    assert asyncio.run(get_mid_price(ex, "BTC/USDT")) == 100
    assert ex.calls == 1


def test_fetch_curr_price():
    ex = FakeExchange()
    assert asyncio.run(fetch_curr_price(ex, "BTC/USDT")) == 100
    assert ex.calls == 1


def test_get_price_amount():
    ex = FakeExchange()
    amount, returned = asyncio.run(get_price(ex, "BTC/USDT", 1000))
    assert amount == 10
    assert returned is ex
    assert ex.calls == 1


def test_fetch_ticker_runs_off_loop_thread():
    ex = FakeExchange()

    async def run():
        loop_thread = threading.get_ident()
        await get_mid_price(ex, "BTC/USDT")
        return loop_thread

    loop_thread = asyncio.run(run())
    assert ex.thread_ids[0] != loop_thread
