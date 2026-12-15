# Solana Pool Risk Scout

A read-only agent that screens Solana DEX pools — trending and newly created —
with transparent risk rules, and writes a short daily brief. Every figure in
the brief is copied from the API response and links back to the pool on
GeckoTerminal / Solscan, so any reader (or judge) can verify it in one click.
No wallet, no signing, no trading, no funds. Built for the Superteam Earn
**Long Tail: AI Agents with CoinGecko Data** track (new-pool scout idea).

**Live demo:** https://waxyao.github.io/solana-pool-risk-scout/
(a generated brief snapshot; regenerate it any time with `--html`, see below)

![Demo brief](docs/screenshots/demo-brief.png)
![Risk cards](docs/screenshots/risk-cards.png)
![Terminal run](docs/screenshots/terminal-run.png)

## The problem

New Solana pools appear every minute, and most are traps: a few hundred
dollars of liquidity, minutes old, already down 90%. Checking each one by
hand on a DEX aggregator is slow, and hype accounts never show the numbers
that matter. This scout does the boring first pass automatically: it scans
40 pools per run, scores the obvious risks with rules you can read in one
screen of code, and explains *why* each pool was flagged, citing the exact
figure that triggered the flag.

## How it works

1. Fetch Solana `trending_pools` + `new_pools` (20 + 20, deduped).
2. Score each pool 0–100 with deterministic rules:
   - very thin / thin liquidity (reserve < $10k / < $50k), or no reserve reported
   - pool age (< 1h, < 24h, < 1 week)
   - extreme price moves (24h > ±200%, 1h > ±50%)
   - sell-heavy flow (24h sells > 1.5× buys)
   - volume/reserve ratio > 20× (possible wash activity)
3. Verdict: **AVOID** ≥ 50, **CAUTION** ≥ 25, otherwise **WATCH**.
4. Emit the highest-risk trending + new pools as Markdown, JSON, or a static
   HTML page, each with GeckoTerminal and Solscan links.

## Setup (judge: run it in under a minute, $0)

Requires Python 3.10+. No dependencies, no API key needed.

```bash
git clone https://github.com/waxyao/solana-pool-risk-scout.git
cd solana-pool-risk-scout
python3 agent.py                 # Markdown brief to stdout
python3 agent.py --json          # machine-readable brief
python3 agent.py --top 20 --out brief.md --html docs/index.html
python3 tests/test_agent.py      # offline tests for the risk rules
```

Optional: copy `.env.example` to `.env`-style environment variables — set
`COINGECKO_DEMO_API_KEY` (free Demo plan) or `COINGECKO_API_KEY`
(Analyst/Lite) and export it; the agent then calls the CoinGecko API onchain
endpoints directly. Never commit a real key (`.env` is gitignored).

## How CoinGecko API is used

CoinGecko data is the core of the product — without it there is no brief.

- **CoinGecko API onchain endpoints** (primary, when a key is set):
  `GET /api/v3/onchain/networks/solana/trending_pools` and
  `GET /api/v3/onchain/networks/solana/new_pools`, authenticated with
  `x-cg-demo-api-key` (free Demo) or `x-cg-pro-api-key` (Analyst/Lite).
  These return pool address, DEX, reserve, 24h volume, price-change
  percentages, buy/sell transaction counts, FDV and pool creation time —
  exactly the fields the risk rules consume.
- **GeckoTerminal API** (CoinGecko's onchain data product, keyless fallback):
  `GET /api/v2/networks/solana/trending_pools` and `.../new_pools`.
  Keyless requests to the CoinGecko onchain endpoints are rejected
  (HTTP 401, verified 2026-12-15), so the agent falls back automatically;
  the brief always states which source served the data.
- **CoinGecko simple/price** (keyless): `GET /api/v3/simple/price?ids=solana`
  for SOL/USD context in the brief header.

The agent never invents numbers: flags quote the API figure that triggered
them, and each pool links to its GeckoTerminal page. Attribution follows the
CoinGecko attribution guide: "On-chain data powered by CoinGecko /
GeckoTerminal" appears in the brief, the demo page, and this README.

## How Solana is used

The agent is Solana-native end to end:

- It only scans the **Solana** network (`networks/solana/...`): Solana DEX
  pools on Pump.fun/PumpSwap, Raydium, Meteora, Orca and others, identified
  by their onchain pool addresses.
- Every flagged pool links to its **Solscan** account page and its
  GeckoTerminal Solana pool page for onchain verification.
- It is deliberately **read-only**: no wallet connection, no transaction
  signing, no trading. The track FAQ explicitly welcomes research /
  monitoring / reporting agents that don't trade. A natural next step is a
  Telegram/Discord daily brief or a Solana Agent Kit plugin that checks a
  pool's risk score before any swap.

## Sample output

See [`sample-brief.md`](sample-brief.md) for a real generated brief
(40 pools scanned, highest-risk trending + new pools, AVOID/CAUTION/WATCH
verdicts with cited figures).

## Built during the hackathon

Built from scratch on 2026-12-14/15 for this track. Not a template or
Builder Kit recipe; the risk rules, scoring, renderers and tests are original.

## Safety & disclaimer

Read-only research only. Not financial advice. Risk scores are a screening
aid, not a guarantee about any token.

On-chain data powered by [CoinGecko](https://www.coingecko.com) /
[GeckoTerminal](https://www.geckoterminal.com).

## License

MIT — see [LICENSE](LICENSE).
