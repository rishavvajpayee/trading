import asyncio
import inspect

import pytest

from exchange_config import exchange as exchange_module


def test_whitebit_uses_whitebit_keys(monkeypatch):
    monkeypatch.setenv("WHITEBIT_API_KEY", "wk")
    monkeypatch.setenv("WHITEBIT_API_SECRET", "ws")
    monkeypatch.setenv("BINANCE_API_KEY", "bk")
    monkeypatch.setenv("BINANCE_API_SECRET", "bs")
    ex = asyncio.run(exchange_module.get_exchange("whitebit"))
    assert ex.apiKey == "wk"
    assert ex.secret == "ws"


def test_binance_uses_binance_keys(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bk")
    monkeypatch.setenv("BINANCE_API_SECRET", "bs")
    ex = asyncio.run(exchange_module.get_exchange("binance"))
    assert ex.apiKey == "bk"
    assert ex.secret == "bs"


@pytest.mark.parametrize("name", ["xyx", "unknown"])
def test_unknown_exchange(name):
    with pytest.raises(Exception, match="No definition of this exchange"):
        asyncio.run(exchange_module.get_exchange(name))


def test_no_eval_in_source():
    assert "eval(" not in inspect.getsource(exchange_module)
