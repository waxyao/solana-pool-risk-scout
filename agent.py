#!/usr/bin/env python3
"""Solana Pool Risk Scout — a read-only AI-agent-style scout for Solana DEX pools.

What it does
------------
Fetches Solana trending + newly created DEX pools from CoinGecko's onchain
data, scores each pool with transparent, deterministic risk rules, and writes
a short daily brief (Markdown, JSON, or a static HTML demo page). Every figure
in the brief is copied from the API response — nothing is invented, and every
pool links back to its GeckoTerminal / Solscan page so a reader can verify it.

Safety: read-only research only. No wallet, no signing, no trading, no funds.

Data sources (both CoinGecko, $0 to run)
----------------------------------------
1. CoinGecko API onchain endpoints
   (https://api.coingecko.com/api/v3/onchain/networks/solana/...)
   Works with a free Demo key (COINGECKO_DEMO_API_KEY) or an Analyst/Lite key
   (COINGECKO_API_KEY). Keyless requests to these endpoints are rejected.
2. GeckoTerminal API (CoinGecko's onchain data product)
   (https://api.geckoterminal.com/api/v2/networks/solana/...)
   Free and keyless; used automatically as the fallback so the agent runs
   with zero setup and zero cost.
Plus CoinGecko simple/price for SOL/USD context (keyless).

Attribution: On-chain data powered by CoinGecko / GeckoTerminal.
Not financial advice.
"""
import argparse
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

CG_BASE = "https://api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
NETWORK = "solana"


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #
def _get_json(url, headers=None):
    req = urllib.request.Request(
        url, headers={"accept": "application/json", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_coingecko_pools(kind):
    """kind: 'trending_pools' | 'new_pools'. Needs a CoinGecko API key."""
    headers = {}
    demo_key = os.environ.get("COINGECKO_DEMO_API_KEY")
    pro_key = os.environ.get("COINGECKO_API_KEY")
    if pro_key:
        headers["x-cg-pro-api-key"] = pro_key
    elif demo_key:
        headers["x-cg-demo-api-key"] = demo_key
    data = _get_json(f"{CG_BASE}/onchain/networks/{NETWORK}/{kind}", headers)
    return data.get("data", [])


def fetch_geckoterminal_pools(kind):
    data = _get_json(f"{GT_BASE}/networks/{NETWORK}/{kind}")
    return data.get("data", [])


def fetch_pools(kind, source="auto"):
    """Return (pools, source_label). auto = CoinGecko first, GeckoTerminal fallback."""
    if source in ("auto", "coingecko"):
        try:
            pools = fetch_coingecko_pools(kind)
            if pools:
                return pools, "CoinGecko API"
        except (urllib.error.URLError, TimeoutError, ValueError):
            if source == "coingecko":
                raise
    pools = fetch_geckoterminal_pools(kind)
    return pools, "GeckoTerminal API (CoinGecko onchain data)"


def fetch_sol_price_usd():
    try:
        data = _get_json(f"{CG_BASE}/simple/price?ids=solana&vs_currencies=usd")
        return float(data["solana"]["usd"])
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Risk scoring — transparent rules, each flag cites the API figure behind it
# --------------------------------------------------------------------------- #
def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def assess(pool, now):
    a = pool.get("attributes", {})
    rel = pool.get("relationships", {}) or {}
    dex = ((rel.get("dex") or {}).get("data") or {}).get("id", "unknown-dex")
    reserve = fnum(a.get("reserve_in_usd"))
    vol24 = fnum((a.get("volume_usd") or {}).get("h24"))
    chg = a.get("price_change_percentage") or {}
    h24 = fnum(chg.get("h24"))
    h1 = fnum(chg.get("h1"))
    tx = (a.get("transactions") or {}).get("h24") or {}
    buys, sells = tx.get("buys"), tx.get("sells")

    age_h = None
    created = a.get("pool_created_at")
    if created:
        age_h = (
            now - datetime.fromisoformat(created.replace("Z", "+00:00"))
        ).total_seconds() / 3600

    flags = []  # (points, reason with the figure that triggered it)
    if reserve is None:
        flags.append((25, "no reserve/liquidity figure reported"))
    elif reserve < 10_000:
        flags.append((35, f"very thin liquidity (reserve ${reserve:,.0f})"))
    elif reserve < 50_000:
        flags.append((20, f"thin liquidity (reserve ${reserve:,.0f})"))
    if age_h is not None:
        if age_h < 1:
            mins = max(1, round(age_h * 60))
            flags.append((30, f"pool only {mins} minute{'s' if mins != 1 else ''} old"))
        elif age_h < 24:
            flags.append((20, f"pool only {age_h:.1f}h old"))
        elif age_h < 24 * 7:
            flags.append((8, f"pool under a week old ({age_h / 24:.1f} days)"))
    if h24 is not None and abs(h24) > 200:
        flags.append((20, f"extreme 24h move ({h24:+.0f}%)"))
    if h1 is not None and abs(h1) > 50:
        flags.append((10, f"extreme 1h move ({h1:+.0f}%)"))
    if buys and sells and sells > buys * 1.5:
        flags.append((15, f"sell-heavy flow (24h buys {buys} vs sells {sells})"))
    if vol24 is not None and reserve:
        ratio = vol24 / reserve
        if ratio > 20:
            flags.append(
                (15, f"volume/reserve ratio {ratio:.0f}x (possible wash activity)")
            )

    score = min(100, sum(p for p, _ in flags))
    verdict = "AVOID" if score >= 50 else "CAUTION" if score >= 25 else "WATCH"
    address = a.get("address")
    return {
        "name": a.get("name", "unknown pool"),
        "address": address,
        "dex": dex,
        "base_token_price_usd": fnum(a.get("base_token_price_usd")),
        "reserve_usd": reserve,
        "volume_24h_usd": vol24,
        "price_change_24h_pct": h24,
        "price_change_1h_pct": h1,
        "fdv_usd": fnum(a.get("fdv_usd")),
        "pool_age_hours": age_h,
        "buys_24h": buys,
        "sells_24h": sells,
        "risk_score": score,
        "verdict": verdict,
        "risk_flags": [reason for _, reason in flags],
        "geckoterminal_url": f"https://www.geckoterminal.com/solana/pools/{address}",
        "solscan_url": f"https://solscan.io/account/{address}",
    }


def scout(source="auto", top=10):
    now = datetime.now(timezone.utc)
    seen, assessed, sources = {}, [], set()
    for kind in ("trending_pools", "new_pools"):
        pools, label = fetch_pools(kind, source)
        sources.add(label)
        for pool in pools:
            addr = (pool.get("attributes") or {}).get("address")
            if not addr or addr in seen:
                continue
            seen[addr] = True
            item = assess(pool, now)
            item["feed"] = "trending" if kind == "trending_pools" else "new"
            assessed.append(item)
    assessed.sort(key=lambda x: x["risk_score"], reverse=True)
    # Balance the brief: highest-risk trending pools + highest-risk new pools.
    half = max(1, top // 2)
    selected = [p for p in assessed if p["feed"] == "trending"][:half]
    selected += [p for p in assessed if p["feed"] == "new"][: top - len(selected)]
    if len(selected) < top:
        chosen = {p["address"] for p in selected}
        selected += [p for p in assessed if p["address"] not in chosen][: top - len(selected)]
    selected.sort(key=lambda x: x["risk_score"], reverse=True)
    return {
        "generated_at": now.isoformat(),
        "network": "Solana",
        "data_source": " + ".join(sorted(sources)),
        "sol_price_usd": fetch_sol_price_usd(),
        "pools_scanned": len(assessed),
        "pools": selected,
        "attribution": "On-chain data powered by CoinGecko / GeckoTerminal",
        "disclaimer": "Read-only research, not financial advice. No wallet, no trading.",
    }


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def money(v):
    return "n/a" if v is None else f"${v:,.0f}"


def render_markdown(report):
    lines = [
        "# Solana Pool Risk Brief",
        "",
        f"Generated {report['generated_at']} · Network: Solana · "
        f"Pools scanned: {report['pools_scanned']} · "
        f"SOL/USD: {money(report['sol_price_usd'])}",
        f"Data source: {report['data_source']}. "
        "On-chain data powered by [CoinGecko](https://www.coingecko.com) / "
        "[GeckoTerminal](https://www.geckoterminal.com). "
        "Read-only research, not financial advice.",
        "",
        "Risk score 0-100 from transparent rules (thin liquidity, pool age, "
        "extreme moves, sell-heavy flow, volume/reserve ratio). "
        "AVOID >= 50, CAUTION >= 25, otherwise WATCH. Highest risk first.",
        "",
    ]
    for p in report["pools"]:
        lines.append(f"## [{p['verdict']} · {p['risk_score']}/100] {p['name']} ({p['dex']}, {p.get('feed', 'trending')})")
        lines.append(f"- Pool: `{p['address']}` (Solana) — [GeckoTerminal]({p['geckoterminal_url']}) · [Solscan]({p['solscan_url']})")
        lines.append(f"- Reserve: {money(p['reserve_usd'])} · 24h volume: {money(p['volume_24h_usd'])} · FDV: {money(p['fdv_usd'])}")
        if p["price_change_24h_pct"] is not None:
            lines.append(f"- 24h price change: {p['price_change_24h_pct']:+.1f}%")
        if p["pool_age_hours"] is not None:
            lines.append(f"- Pool age: {p['pool_age_hours'] / 24:.1f} days")
        lines.append(
            "- Risk flags: "
            + ("; ".join(p["risk_flags"]) if p["risk_flags"] else "none of the checked flags triggered")
        )
        lines.append("")
    return "\n".join(lines)


VERDICT_COLOR = {"AVOID": "#c0392b", "CAUTION": "#d4850a", "WATCH": "#1e8449"}


def render_html(report):
    cards = []
    for p in report["pools"]:
        flags = "".join(f"<li>{html.escape(f)}</li>" for f in p["risk_flags"]) or "<li>none of the checked flags triggered</li>"
        chg = "n/a" if p["price_change_24h_pct"] is None else f"{p['price_change_24h_pct']:+.1f}%"
        age = "n/a" if p["pool_age_hours"] is None else f"{p['pool_age_hours'] / 24:.1f} days"
        cards.append(f"""
    <article class="card">
      <h2><span class="badge" style="background:{VERDICT_COLOR[p['verdict']]}">{p['verdict']} · {p['risk_score']}/100</span>
      {html.escape(p['name'])} <small>({html.escape(p['dex'])}, {p.get('feed', 'trending')})</small></h2>
      <p class="addr">Pool <code>{html.escape(p['address'] or '')}</code> (Solana) ·
        <a href="{p['geckoterminal_url']}">GeckoTerminal</a> · <a href="{p['solscan_url']}">Solscan</a></p>
      <p>Reserve {money(p['reserve_usd'])} · 24h volume {money(p['volume_24h_usd'])} ·
         FDV {money(p['fdv_usd'])} · 24h change {chg} · Pool age {age}</p>
      <ul>{flags}</ul>
    </article>""")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Pool Risk Scout — live demo brief</title>
<style>
 body{{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;line-height:1.5;color:#17202a}}
 .card{{border:1px solid #d5dbdb;border-radius:10px;padding:1rem 1.2rem;margin:1rem 0}}
 .badge{{color:#fff;border-radius:6px;padding:.15rem .5rem;font-size:.85rem;vertical-align:middle}}
 code{{word-break:break-all}} .addr{{color:#555}} footer{{color:#555;font-size:.9rem;margin-top:2rem}}
 pre{{background:#f4f6f7;padding:1rem;border-radius:8px;overflow-x:auto}}
</style></head><body>
<h1>Solana Pool Risk Scout</h1>
<p>A read-only agent that screens Solana DEX pools (trending + newly created)
with transparent risk rules and writes a short brief. Every figure comes from
the API response and links back to the pool so you can verify it.
No wallet, no signing, no trading.</p>
<p><strong>Brief generated:</strong> {html.escape(report['generated_at'])} ·
<strong>Pools scanned:</strong> {report['pools_scanned']} ·
<strong>SOL/USD:</strong> {money(report['sol_price_usd'])} ·
<strong>Data source:</strong> {html.escape(report['data_source'])}</p>
<p>Risk score 0–100 (thin liquidity, pool age, extreme moves, sell-heavy flow,
volume/reserve ratio). <strong>AVOID</strong> ≥ 50, <strong>CAUTION</strong> ≥ 25,
otherwise <strong>WATCH</strong>. Highest risk first.</p>
{''.join(cards)}
<h2>Run it yourself ($0, no API key needed)</h2>
<pre>git clone https://github.com/waxyao/solana-pool-risk-scout.git
cd solana-pool-risk-scout
python3 agent.py            # Markdown brief to stdout
python3 agent.py --json     # machine-readable brief
python3 agent.py --html docs/index.html   # regenerate this page</pre>
<p>Optional: set <code>COINGECKO_DEMO_API_KEY</code> (free Demo plan) or
<code>COINGECKO_API_KEY</code> (Analyst/Lite) and the agent uses the CoinGecko
API onchain endpoints directly; without a key it falls back to the free,
keyless GeckoTerminal API.</p>
<footer>On-chain data powered by <a href="https://www.coingecko.com">CoinGecko</a> /
<a href="https://www.geckoterminal.com">GeckoTerminal</a>.
Read-only research, not financial advice.</footer>
</body></html>
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Solana Pool Risk Scout (read-only)")
    ap.add_argument("--top", type=int, default=10, help="pools to include (default 10)")
    ap.add_argument(
        "--source",
        choices=["auto", "coingecko", "geckoterminal"],
        default="auto",
        help="auto = CoinGecko API first, GeckoTerminal keyless fallback",
    )
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    ap.add_argument("--out", help="also write the Markdown brief to this path")
    ap.add_argument("--html", help="also write a static HTML demo page to this path")
    args = ap.parse_args(argv)

    report = scout(source=args.source, top=args.top)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_markdown(report))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(render_markdown(report))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(render_html(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
