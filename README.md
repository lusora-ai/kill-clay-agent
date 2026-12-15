# Kill Clay — a B2B buyer-signal agent in iMessage

**The subscription it kills:** Clay ($185/mo) and LinkedIn Sales Navigator
($39.99/mo) — the tools B2B salespeople pay for to find buyers showing intent.

**What it does:** Text the agent one line in iMessage —

> find gyms asking for equipment suppliers this week

— and it replies with a short list of live buyer signals: who is asking,
why now, and the reply angle. No dashboard, no seats, no subscription.
Data comes from [Monid](https://monid.ai) pay-per-call endpoints
(discover → inspect → run, hard cost cap per run); the iMessage line and
agent hosting come from [Keiki](https://onkeiki.com).

Built for the Keiki × Monid hackathon ("Kill subscriptions. Win prizes.")
by a gym-equipment export sales manager. The screening logic is not a
demo invention: it is ported from the "scout" role in a real export-sales
team that runs this workflow daily — dedup before research, lock the
current decision-maker by company size, evidence-tier every contact,
score deal potential separately, and hard-filter into three tables.
Only the method was ported; no customer data is in this repo, and mock
mode uses fictional companies.

## Demo

<!-- TODO: replace with demo video / screenshots before submitting -->
- Demo video: _placeholder_
- iMessage screenshot: _placeholder_

## Run it locally (mock mode, no keys)

```bash
cd src
python3 agent.py "find gyms asking for equipment suppliers this week"
```

Without `MONID_API_KEY` it runs clearly-labelled fictional candidates
through the real scout pipeline, so the full flow runs anywhere.

## Run it live

1. Create a Monid account, add an API key from the dashboard
   (new accounts get $1 free credit, no card).
2. Create a Keiki account, add an iMessage line to your agent, and point
   its turn dispatch URL at your deployment of `src/server.py`
   (`POST /keiki/turn`), or host the agent on Keiki and give it the
   Monid tool.
3. Set env vars (see `.env.example`): `MONID_API_KEY`,
   `MONID_MAX_COST` (per-run cap, default $0.05), `PORT`.

```bash
cd src
MONID_API_KEY=... python3 server.py
```

## How it works

```
iMessage ──▶ Keiki line ──▶ POST /keiki/turn ──▶ agent.py
                                                      │
                              monid_client: per search-grid cell,
                              discover → inspect → run (maxCost cap)
                                                      │
                              scout.run_pipeline: dedup → qualify →
                              role tier → evidence tier → score →
                              three-table hard filter
                                                      │
iMessage ◀── Keiki reply ◀── research cards ◀────────┘
```

- `src/agent.py` — transport-agnostic brain: text in, research cards out.
- `src/scout.py` — the ported workflow: scope/exclusions, search grids,
  team dedup registry, five-minute qualification, decision-maker tiering
  by company size, A/B contact-evidence tiers (never guessed emails),
  deal-potential rubric, three-table hard filter.
- `src/monid_client.py` — Monid discover/inspect/run per grid cell with a
  per-run cost cap; fictional-candidate mock when no key is set.
- `src/server.py` — stdlib webhook server for Keiki turns.
  Add Keiki's documented signature verification before production use.

## Cost

A run costs cents, not $185/month: Monid endpoints are priced per call
(typically fractions of a cent to a few cents), and `maxCost` refuses
any run estimated above your cap. You only pay when you ask.

## License

MIT
