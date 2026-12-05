import ast
import asyncio
import logging
import os
import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from bot_utils import utils  # noqa: E402
from exchange_config import exchange as exchange_module  # noqa: E402


def _set_env(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bin-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "bin-secret")
    monkeypatch.setenv("WHITEBIT_API_KEY", "wb-key")
    monkeypatch.setenv("WHITEBIT_API_SECRET", "wb-secret")


def test_ac5_binance_uses_binance_credentials(monkeypatch):
    _set_env(monkeypatch)
    ex = asyncio.run(exchange_module.get_exchange("binance"))
    assert ex.id == "binance"
    assert ex.apiKey == "bin-key"
    assert ex.secret == "bin-secret"


def test_ac5_whitebit_uses_whitebit_credentials(monkeypatch):
    _set_env(monkeypatch)
    ex = asyncio.run(exchange_module.get_exchange("whitebit"))
    assert ex.id == "whitebit"
    assert ex.apiKey == "wb-key"
    assert ex.secret == "wb-secret"


@pytest.mark.parametrize("name", ["xyx", "xyz", "kraken-not-here", ""])
def test_ac5_unknown_exchange_raises_existing_message(monkeypatch, name):
    _set_env(monkeypatch)
    with pytest.raises(Exception, match="No definition of this exchange"):
        asyncio.run(exchange_module.get_exchange(name))


def test_ac5_no_eval_and_no_xyx_in_exchange_source():
    source = (APP_DIR / "exchange_config" / "exchange.py").read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in ("eval", "exec")
    assert "xyx" not in source
    assert "XYZ_API" not in source


def test_ac5_exchange_name_is_not_evaluated(monkeypatch):
    _set_env(monkeypatch)
    marker = APP_DIR / "tests" / "_eval_marker.tmp"
    if marker.exists():
        marker.unlink()
    payload = f"binance\"); open({str(marker)!r}, 'w').write('x'); (\""
    with pytest.raises(Exception):
        asyncio.run(exchange_module.get_exchange(payload))
    assert not marker.exists()


def _print_calls(path):
    tree = ast.parse(path.read_text())
    return [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "print"
    ]


@pytest.mark.parametrize(
    "relpath", ["bot_utils/utils.py", "trading_bot/bot.py", "main.py"]
)
def test_ac7_no_print_calls_and_logging_used(relpath):
    path = APP_DIR / relpath
    assert _print_calls(path) == []
    assert "logging" in path.read_text()


class _FakeExchange:
    def fetch_ticker(self, ticker):
        return {"ask": 101, "bid": 99}

    def fetch_balance(self):
        return {"total": {"BTC": 2.3456789, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        return {"id": "order-marker-777"}


class _FakeWebsocket:
    async def send(self, message):
        pass


def test_ac7_trade_flow_writes_nothing_to_stdout(capsys):
    asyncio.run(
        utils.sell_function(
            response=1000,
            websocket=_FakeWebsocket(),
            uid="uid1",
            pt_buy=150,
            pt_sell=None,
            done_number_of_trades=0,
            total_pnl=0,
            exchange=_FakeExchange(),
            symbol="BTC/USDT",
            price=1000,
        )
    )
    out = capsys.readouterr().out
    assert out == ""


def test_ac7_balances_not_logged_at_info_or_above(caplog):
    with caplog.at_level(logging.INFO):
        asyncio.run(
            utils.sell_function(
                response=1000,
                websocket=_FakeWebsocket(),
                uid="uid1",
                pt_buy=150,
                pt_sell=None,
                done_number_of_trades=0,
                total_pnl=0,
                exchange=_FakeExchange(),
                symbol="BTC/USDT",
                price=1000,
            )
        )
        asyncio.run(utils.getbalance(_FakeExchange(), "BTC/USDT"))
    for record in caplog.records:
        if record.levelno >= logging.INFO:
            assert "2.3456789" not in record.getMessage()
