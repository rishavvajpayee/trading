"""Tests for get_exchange"""
import asyncio
import inspect

import ccxt
import pytest

from exchange_config import exchange as exchange_module


def test_binance_keys(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bk")
    monkeypatch.setenv("BINANCE_API_SECRET", "bs")
    ex = asyncio.run(exchange_module.get_exchange("binance"))
    assert isinstance(ex, ccxt.binance)
    assert (ex.apiKey, ex.secret) == ("bk", "bs")


def test_whitebit_keys(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bk")
    monkeypatch.setenv("WHITEBIT_API_KEY", "wk")
    monkeypatch.setenv("WHITEBIT_API_SECRET", "ws")
    ex = asyncio.run(exchange_module.get_exchange("whitebit"))
    assert isinstance(ex, ccxt.whitebit)
    assert (ex.apiKey, ex.secret) == ("wk", "ws")


@pytest.mark.parametrize("name", ["xyx", "nope"])
def test_unknown_exchange(name):
    with pytest.raises(Exception, match="Unsupported exchange"):
        asyncio.run(exchange_module.get_exchange(name))


def test_source_has_no_dynamic_code():
    assert "ev" + "al(" not in inspect.getsource(exchange_module)
