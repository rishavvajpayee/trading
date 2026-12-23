"""Tests for the stop-loss/profit margin check"""
import asyncio

from bot_utils.utils import check


def test_check_margins():
    assert asyncio.run(check(None, stop_loss=1, buy=1000, profit=2)) == (990, 1020)


def test_check_defaults():
    stop_loss, profit = asyncio.run(check(None))
    assert abs(stop_loss - (1023 - 1.023)) < 1e-9
    assert abs(profit - (1023 + 2.046)) < 1e-9
