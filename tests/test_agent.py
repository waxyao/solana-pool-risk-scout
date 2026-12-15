#!/usr/bin/env python3
"""Offline tests for the risk rules (no network). Run: python3 tests/test_agent.py"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import agent  # noqa: E402

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def pool(**attrs):
    base = {
        "name": "TEST / SOL",
        "address": "TestPool1111111111111111111111111111111111",
        "reserve_in_usd": "500000",
        "volume_usd": {"h24": "100000"},
        "price_change_percentage": {"h24": "5.0", "h1": "1.0"},
        "transactions": {"h24": {"buys": 100, "sells": 90}},
        "pool_created_at": "2025-01-01T00:00:00Z",
        "fdv_usd": "1000000",
        "base_token_price_usd": "0.01",
    }
    base.update(attrs)
    return {"attributes": base, "relationships": {"dex": {"data": {"id": "raydium"}}}}


def test_healthy_pool_is_watch():
    r = agent.assess(pool(), NOW)
    assert r["verdict"] == "WATCH" and r["risk_score"] == 0, r


def test_thin_new_extreme_pool_is_avoid():
    r = agent.assess(
        pool(
            reserve_in_usd="3000",
            volume_usd={"h24": "900000"},
            price_change_percentage={"h24": "1500", "h1": "80"},
            transactions={"h24": {"buys": 10, "sells": 100}},
            pool_created_at="2026-12-14T23:30:00Z",
        ),
        NOW,
    )
    assert r["verdict"] == "AVOID" and r["risk_score"] >= 50, r
    assert len(r["risk_flags"]) >= 4, r


def test_missing_reserve_is_flagged_not_fatal():
    r = agent.assess(pool(reserve_in_usd=None), NOW)
    assert any("no reserve" in f for f in r["risk_flags"]), r


def test_renderers_include_attribution():
    report = {
        "generated_at": NOW.isoformat(),
        "data_source": "GeckoTerminal API (CoinGecko onchain data)",
        "sol_price_usd": 55.0,
        "pools_scanned": 1,
        "pools": [agent.assess(pool(), NOW)],
    }
    assert "CoinGecko" in agent.render_markdown(report)
    assert "On-chain data powered by" in agent.render_html(report)


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
    print("all tests passed")
