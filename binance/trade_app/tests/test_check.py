import asyncio

import pytest

from bot_utils.utils import check


def test_check_custom_values():
    stop_loss, profit = asyncio.run(check(None, stop_loss=1, buy=1000, profit=2))
    assert stop_loss == 990
    assert profit == 1020


def test_check_defaults():
    stop_loss, profit = asyncio.run(check(None, buy=1000))
    assert stop_loss == pytest.approx(999)
    assert profit == pytest.approx(1002)
