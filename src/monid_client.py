"""Monid client: the scout's data source, pay-per-call.

Live mode (MONID_API_KEY set) — verified against api.monid.ai
2026-12-15:
  POST /v1/discover {query, limit} -> {results: [{provider, endpoint,
      description, price: {type, amount: {value, currency}}, score}]}
  POST /v1/inspect {provider, endpoint} -> {input: {body|queryParams:
      JSON schema}, price, summary}
  POST /v1/run {provider, endpoint, input: {body|queryParams}} ->
      {status, output, billing: {reportedCost}, price}
Discover/inspect are free; only run spends, and we refuse any
endpoint priced above MONID_MAX_COST (default $0.01) before running.

Signal sources wired today (both free tier, $0/call):
  sft /free/reddit/search   {query, limit, postedWithin}
      -> {posts: [{id, url, author, title, subreddit, likes,
                   comments, postedAt}]}
  sft /free/linkedin/search {title|company|location|keywords, limit}
      -> people with name/headline/title/company/location/linkedinUrl
         (no emails — evidence tier stays "none" until a public page
         binds name + same-domain email; the scout never guesses)

Mock mode (no key): clearly-labelled FICTIONAL candidates through
the same pipeline.
"""
import json
import os
import urllib.error
import urllib.request

from scout import run_pipeline

API_BASE = os.environ.get("MONID_API_BASE", "https://api.monid.ai/v1")
MAX_COST = float(os.environ.get("MONID_MAX_COST", "0.01"))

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
    {  # B-tier: only a public mailbox -> needs verification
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
    {  # Excluded: single-site gym
        "company": "Downtown Fitness Club (fictional)",
        "domain": "downtownfitness.example", "country": "US",
        "buyer_type": "single_gym", "company_size": "small",
        "contact_name": "Cara Demo", "title": "Owner",
        "email": "cara@downtownfitness.example",
        "email_source_url": "https://downtownfitness.example/about",
        "source_date": "2026-12-08", "import_evidence": 0,
        "focus_matches": ["training racks"], "similarity": 0,
    },
    {  # Skipped: former title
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
        f"{API_BASE}{path}", data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:  # e.g. 404 = no match, not fatal
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"error": f"HTTP {e.code}"}


def _price(endpoint: dict) -> float:
    try:
        return float(endpoint["price"]["amount"]["value"])
    except (KeyError, TypeError, ValueError):
        return float("inf")


def discover(api_key, query, limit=5):
    """Free. Returns endpoints cheapest-first."""
    found = _post("/discover", {"query": query, "limit": limit}, api_key)
    return sorted(found.get("results") or [], key=_price)


def run_endpoint(api_key, provider, endpoint, body):
    """Inspect (free), refuse over-cap prices, then run.
    Returns (output, cost_usd, note)."""
    detail = _post("/inspect", {"provider": provider,
                                "endpoint": endpoint}, api_key)
    price = _price(detail)
    if price > MAX_COST:
        return None, 0.0, f"{provider}{endpoint} ${price} over cap, skipped"
    run = _post("/run", {"provider": provider, "endpoint": endpoint,
                         "input": {"body": body}}, api_key)
    cost = (run.get("billing") or {}).get("reportedCost", {}).get("value", 0)
    # reportedCost unit is MICRO_DOLLAR on free tier; price is the cap.
    return run.get("output"), min(price, MAX_COST), \
        f"{provider}{endpoint} ${price}/call status={run.get('status')}"


def _reddit_candidates(api_key, keywords, notes):
    """Demand signals: real posts, honestly tiered needs-verification
    (a post is a timing signal, not a verified buyer)."""
    output, cost, note = run_endpoint(
        api_key, "sft", "/free/reddit/search",
        {"query": keywords, "limit": 5, "postedWithin": "this-year"})
    notes.append(note)
    candidates = []
    for post in (output or {}).get("posts") or []:
        candidates.append({
            "company": f"r/{post.get('subreddit')} signal: "
                       f"{(post.get('title') or '')[:60]}",
            "domain": "", "country": None, "buyer_type": "signal",
            "company_size": "unknown",
            "contact_name": (post.get("author") or {}).get("handle"),
            "title": "", "email": None,
            "email_source_url": post.get("url"),
            "source_date": (post.get("postedAt") or "")[:10],
            "import_evidence": 0, "focus_matches": [], "similarity": 0,
            "timing_signal": f"{post.get('comments')} comments, "
                             f"{post.get('likes')} likes on Reddit",
            "weight_unit": "unknown",
            "customer_fact": post.get("title"),
        })
    return candidates, cost


def _linkedin_candidates(api_key, keywords, notes):
    """Decision-maker candidates. No emails from this source, so
    evidence tier is none until same-page evidence is found."""
    output, cost, note = run_endpoint(
        api_key, "sft", "/free/linkedin/search",
        {"title": "Purchasing Manager", "keywords": keywords, "limit": 10})
    notes.append(note)
    people = (output or {}).get("people") or \
        (output or {}).get("results") or []
    # Scout qualification: keep only fitness-trade employers; a
    # purchasing manager at a hotel is not a buyer for us.
    trade = ("gym", "fitness", "equipment", "sport", "strength")
    people = [p for p in people if any(
        w in f"{p.get('company','')} {p.get('headline','')}".lower()
        for w in trade)][:5]
    candidates = []
    for person in people:
        candidates.append({
            "company": person.get("company"), "domain": "",
            "country": person.get("location"),
            "buyer_type": "distributor", "company_size": "unknown",
            "contact_name": person.get("name"),
            "title": person.get("title") or person.get("headline") or "",
            "email": None,
            "email_source_url": person.get("linkedinUrl"),
            "source_date": None, "import_evidence": 0,
            "focus_matches": [], "similarity": 0,
            "timing_signal": None, "weight_unit": "unknown",
            "customer_fact": person.get("headline"),
        })
    return candidates, cost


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
    # Few keywords: Reddit free search requires every word to match.
    keywords = "gym equipment" if "gym" in query.lower() else \
        " ".join(query.split()[:2])
    notes, candidates, spent = [], [], 0.0
    for source in (_reddit_candidates, _linkedin_candidates):
        found, cost = source(api_key, keywords, notes)
        candidates += found
        spent += cost
    result = run_pipeline(candidates, scope=scope)
    result.update(mode="live",
                  note="; ".join(notes) + f"; spent ${spent:.4f}")
    return result
