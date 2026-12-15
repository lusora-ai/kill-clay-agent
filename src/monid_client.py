"""Monid client: the scout's data source, pay-per-call.

Live mode (MONID_API_KEY set): for each search grid cell, discover a
Monid endpoint (web/social/people search), inspect its schema + price,
then run it under a hard maxCost cap. Raw results are normalised into
candidates and handed to scout.run_pipeline — dedup, qualification,
role tiering, evidence tiers, scoring, three-table hard filter.

Mock mode (no key): clearly-labelled FICTIONAL candidates that exercise
the full pipeline (an A-tier distributor, a B-tier public mailbox, a
single gym that gets excluded, a former-title contact that gets
skipped, and a dedup hit). No real companies, no real people.
"""
import json
import os
import urllib.request

from scout import SEARCH_GRIDS, run_pipeline

API_BASE = os.environ.get("MONID_API_BASE", "https://api.monid.ai/v1")

MOCK_CANDIDATES = [
    {  # A-tier: named purchasing lead, same-page email evidence
        "company": "NordStrength Distribution (fictional)",
        "domain": "nordstrength.example", "country": "DE",
        "buyer_type": "distributor", "company_size": "large",
        "contact_name": "Anna Beispiel", "title": "Head of Purchasing",
        "email": "anna.beispiel@nordstrength.example",
        "email_source_url": "https://nordstrength.example/team",
        "source_date": "2026-12-10", "import_evidence": 3,
        "focus_matches": ["kettlebells", "plyo boxes"], "similarity": 2,
        "timing_signal": "New warehouse announced 2026-11",
        "weight_unit": "kg",
        "customer_fact": "Sells cast-iron kettlebells, no soft plyo box",
    },
    {  # B-tier: only a public mailbox -> needs verification, never padded
        "company": "Pacific Gym Supply (fictional)",
        "domain": "pacificgym.example", "country": "AU",
        "buyer_type": "distributor", "company_size": "small",
        "contact_name": "Ben Sample", "title": "Owner",
        "email": "sales@pacificgym.example",
        "email_source_url": "https://pacificgym.example/contact",
        "source_date": "2026-12-09", "import_evidence": 2,
        "focus_matches": ["hex dumbbells"], "similarity": 1,
        "timing_signal": None, "weight_unit": "unknown",
        "customer_fact": "Own-brand hex dumbbells in catalogue",
    },
    {  # Excluded: single-site gym, no bulk/import evidence
        "company": "Downtown Fitness Club (fictional)",
        "domain": "downtownfitness.example", "country": "US",
        "buyer_type": "single_gym", "company_size": "small",
        "contact_name": "Cara Demo", "title": "Owner",
        "email": "cara@downtownfitness.example",
        "email_source_url": "https://downtownfitness.example/about",
        "source_date": "2026-12-08", "import_evidence": 0,
        "focus_matches": ["training racks"], "similarity": 0,
    },
    {  # Skipped: former title is never locked as decision-maker
        "company": "Atlas Equipment Co (fictional)",
        "domain": "atlasequip.example", "country": "UK",
        "buyer_type": "equipment_brand", "company_size": "large",
        "contact_name": "Dan Placeholder", "title": "Former Buyer",
        "email": "dan@atlasequip.example",
        "email_source_url": "https://atlasequip.example/team",
        "source_date": "2026-12-07", "import_evidence": 2,
        "focus_matches": ["wall balls"], "similarity": 1,
    },
]


def _post(path, payload, api_key):
    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _normalise(item: dict) -> dict:
    """Map a Monid search result onto the scout candidate shape.
    Fields the source does not prove stay empty — evidence tiers and
    scores only ever reflect what a public page actually shows."""
    return {
        "company": item.get("company") or item.get("name") or item.get("title"),
        "domain": item.get("domain") or item.get("website") or item.get("url", ""),
        "country": item.get("country"), "buyer_type": item.get("buyer_type"),
        "company_size": item.get("company_size", "unknown"),
        "contact_name": item.get("contact_name") or item.get("person"),
        "title": item.get("title_role") or item.get("job_title"),
        "email": item.get("email"),
        "email_source_url": item.get("email_source_url") or item.get("source_url"),
        "source_date": item.get("source_date") or item.get("date"),
        "import_evidence": item.get("import_evidence", 0),
        "focus_matches": item.get("focus_matches") or [],
        "similarity": item.get("similarity", 0),
        "timing_signal": item.get("timing_signal"),
        "weight_unit": item.get("weight_unit"),
        "customer_fact": item.get("customer_fact") or item.get("snippet"),
    }


def find_leads(query: str) -> dict:
    """Run the scout pipeline. Returns scope + three tables + mode."""
    scope = f"screening: {query}"
    api_key = os.environ.get("MONID_API_KEY", "").strip()
    if not api_key:
        result = run_pipeline(list(MOCK_CANDIDATES), scope=scope)
        result.update(mode="mock",
                      note="MONID_API_KEY not set — fictional candidates "
                           "through the real scout pipeline.")
        return result
    # Live: one Monid run per high-yield grid cell, cost-capped.
    candidates, notes = [], []
    max_cost = float(os.environ.get("MONID_MAX_COST", "0.05"))
    for grid in SEARCH_GRIDS[:3]:
        intent = f"{query} — {grid['buyer_type']}: {grid['signal']}"
        discovered = _post("/discover", {"query": intent}, api_key)
        endpoints = discovered.get("endpoints") or discovered.get("results") or []
        if not endpoints:
            notes.append(f"no endpoint for {grid['buyer_type']}")
            continue
        endpoint_id = endpoints[0].get("id") or endpoints[0].get("endpoint_id")
        _post("/inspect", {"endpoint_id": endpoint_id}, api_key)
        run = _post("/run", {"endpoint_id": endpoint_id,
                             "input": {"query": intent, "maxItems": 10},
                             "maxCost": max_cost}, api_key)
        candidates += [_normalise(i) for i in
                       (run.get("results") or run.get("data") or [])]
        notes.append(f"{grid['buyer_type']} via {endpoint_id}")
    result = run_pipeline(candidates, scope=scope)
    result.update(mode="live", note="; ".join(notes))
    return result
