"""Acceptance tests for FND-1: get_exchange, session secret, logging, repo setup"""
import ast
import asyncio
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import ccxt
import pytest

APP_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = APP_DIR.parent.parent
sys.path.insert(0, str(APP_DIR))

from exchange_config import exchange as exchange_mod  # noqa: E402


def make(name):
    return asyncio.run(exchange_mod.get_exchange(name))


def test_ac3_binance_uses_binance_env(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bkey")
    monkeypatch.setenv("BINANCE_API_SECRET", "bsecret")
    monkeypatch.setenv("WHITEBIT_API_KEY", "wkey")
    monkeypatch.setenv("WHITEBIT_API_SECRET", "wsecret")
    ex = make("binance")
    assert isinstance(ex, ccxt.binance)
    assert (ex.apiKey, ex.secret) == ("bkey", "bsecret")


def test_ac3_whitebit_uses_whitebit_env(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bkey")
    monkeypatch.setenv("BINANCE_API_SECRET", "bsecret")
    monkeypatch.setenv("WHITEBIT_API_KEY", "wkey")
    monkeypatch.setenv("WHITEBIT_API_SECRET", "wsecret")
    ex = make("whitebit")
    assert isinstance(ex, ccxt.whitebit)
    assert (ex.apiKey, ex.secret) == ("wkey", "wsecret")


@pytest.mark.parametrize("name", ["xyx", "kraken-nope", ""])
def test_ac3_unknown_exchange_raises_clear_error(name):
    with pytest.raises(Exception) as err:
        make(name)
    assert str(err.value)
    assert name in str(err.value) or "exchange" in str(err.value).lower()


def test_ac3_no_eval_in_exchange_source():
    tree = ast.parse((APP_DIR / "exchange_config" / "exchange.py").read_text())
    calls = [
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]
    assert "eval" not in calls
    assert "xyx" not in (APP_DIR / "exchange_config" / "exchange.py").read_text()


PROBE = """
import json, logging, sys, types
if "email_validator" not in sys.modules:
    try:
        import email_validator
    except ImportError:
        sys.modules["email_validator"] = types.ModuleType("email_validator")
records = []
class H(logging.Handler):
    def emit(self, r):
        records.append([r.levelname, r.getMessage()])
logging.getLogger().addHandler(H())
import main
from starlette.middleware.sessions import SessionMiddleware
secret = None
for m in main.app.user_middleware:
    if m.cls is SessionMiddleware:
        kw = getattr(m, "kwargs", None) or getattr(m, "options", {})
        secret = kw["secret_key"]
print(json.dumps({"secret": secret, "records": records}))
"""


def load_main(secret):
    env = dict(os.environ)
    env["DATABASE_URL"] = "sqlite:///:memory:"
    env.pop("SESSION_SECRET_KEY", None)
    if secret is not None:
        env["SESSION_SECRET_KEY"] = secret
    out = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=APP_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=100,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_ac4_session_secret_read_from_env():
    res = load_main("my-test-session-secret")
    assert res["secret"] == "my-test-session-secret"


def test_ac4_missing_secret_gives_random_secret_and_warning():
    a, b = load_main(None), load_main(None)
    assert a["secret"] and b["secret"]
    assert a["secret"] != b["secret"]
    assert any(level == "WARNING" for level, _ in a["records"])


def test_ac4_no_hardcoded_secret_in_main():
    src = (APP_DIR / "main.py").read_text()
    assert "SESSION_SECRET_KEY" in src
    assert "12345" not in src


def test_ac5_no_print_calls_in_app_code():
    offenders = []
    for p in APP_DIR.rglob("*.py"):
        parts = set(p.relative_to(APP_DIR).parts)
        if parts & {"tests", "migrations", ".foundry", ".venv", "node_modules"}:
            continue
        for n in ast.walk(ast.parse(p.read_text())):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "print"
            ):
                offenders.append(f"{p}:{n.lineno}")
    assert offenders == []


def test_ac5_otp_value_is_not_logged(monkeypatch, caplog):
    from authentication import login

    monkeypatch.setenv("Admin_email", "admin@example.com")
    monkeypatch.setenv("Admin_password", "pw")
    monkeypatch.setattr(login.random, "randint", lambda a, b: 4321)

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            pass

        def login(self, *a):
            pass

        def sendmail(self, *a):
            pass

    monkeypatch.setattr(login.smtplib, "SMTP", FakeSMTP)
    with caplog.at_level(logging.DEBUG):
        login.send_otp("user@example.com")
    assert "4321" not in caplog.text


def test_ac6_adhoc_script_removed_and_suite_exists():
    assert not (APP_DIR / "exchange_config" / "test.py").exists()
    text = "\n".join(p.read_text() for p in (APP_DIR / "tests").glob("test_*.py"))
    for needle in ("get_mid_price", "check", "buy_function", "sell_function"):
        assert needle in text
    assert "get_exchange" in text


def test_ac7_pytest_runs_as_local_precommit_hook():
    cfg = (REPO_DIR / ".pre-commit-config.yaml").read_text()
    assert "repo: local" in cfg
    local = cfg.split("repo: local", 1)[1]
    assert "id: pytest" in local
    assert "entry: python -m pytest binance/trade_app -q" in local
    assert "language: system" in local
    assert "pass_filenames: false" in local
    # existing hooks are kept
    assert "black" in cfg and "check-docstring-first" in cfg
