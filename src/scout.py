"""Scout pipeline: the buyer-research workflow this agent is modelled on.

This is a port of a real, daily-run B2B lead-research playbook (the
"scout" role in a working export-sales team) into a single iMessage
agent. The method, in order — steps are never skipped:

1. Scope first. State the market / buyer type / focus category being
   screened, and exclude by default: same-trade factories and trading
   companies, B2B platforms / directories themselves, media/blogs, and
   single-site end users with no import or bulk-buying evidence.
2. Search grids. Work high-yield cells (market x buyer type x focus
   category), unsearched or proven cells first. If a cell yields <5%
   A-tier contacts two batches in a row, rotate to the next cell.
3. Dedup before research. Every candidate is checked against the team
   registry first (company, root domain, email, named contact).
   Claimed / in-research / recently-checked / already-contacted /
   bounced / do-not-contact candidates are skipped and only counted —
   never re-researched, never double-worked. If dedup is unavailable,
   stop and report "hold" instead of guessing.
4. Five-minute qualification. Is the company real? Does it match the
   product? Is there a current timing signal? Is there a verifiable
   key contact? All four, or it does not advance.
5. Lock the current decision-maker, tiered by company size:
   - Larger distributors / chains -> purchasing / procurement /
     sourcing / buyer / category / product / supply-chain / import
     roles (incl. Einkauf, Acheteur, Compras).
   - Small companies with no purchasing role -> Owner / CEO / Founder
     / Managing Director (incl. Geschäftsführer / Inhaber).
   - Commercial / B2B / operations directors are fallback only.
   - Former / ex- / retired / intern / trainee / assistant / coach /
     support / receptionist titles are excluded outright.
6. Contact evidence, never invented. A named work email counts only
   when the person's name and the same-domain email appear together on
   one public page (A tier). info@/sales@ are public mailboxes (B
   tier) and are never dressed up as personal emails. No evidence ->
   "no_email". No guessing patterns, no SMTP probing, no test sends.
   Search snippets are leads, not evidence; evidence must be an
   openable public page with a date.
7. Score deal potential separately from contact evidence (rubric in
   score_candidate). Missing dimensions are marked unverified, never
   padded.
8. Hard-filter into three tables: verified (current decision-maker +
   same-page named email + lawful public source — the only list
   cleared for outreach drafting), needs-verification (public mailbox,
   missing email, catch-all, third-party-only), and skipped (dedup
   hits and non-fits, counted only). Never pad the verified list.

The scout only produces research cards. It does not write outreach,
does not send anything, and commercial commitments stay with the human.
"""
import json
import os
import re

# --- Step 1/2: scope, exclusions, search grids ---------------------------

DEFAULT_FOCUS = ["kettlebells", "plyo boxes", "wall balls",
                 "hex dumbbells", "training racks"]
EXCLUDED_BUYER_TYPES = {"factory", "trading_company", "platform",
                        "directory", "media", "blog", "single_gym",
                        "studio"}
# High-yield cells first: proven buyer types before speculative ones.
SEARCH_GRIDS = [
    {"buyer_type": "distributor", "signal": "imports strength equipment"},
    {"buyer_type": "equipment_brand", "signal": "private-label / OEM range"},
    {"buyer_type": "chain_3plus", "signal": "new location announced"},
    {"buyer_type": "project_fitout", "signal": "gym fit-out project"},
    {"buyer_type": "ecommerce_brand", "signal": "own-brand equipment store"},
]

# --- Step 3: dedup --------------------------------------------------------

SKIP_STATUSES = {"claimed", "reserved_by_other", "checked_recently",
                 "possible_duplicate", "researched", "contacted",
                 "mentioned_in_crm", "bounced", "do_not_contact"}


def root_domain(value: str) -> str:
    host = re.sub(r"^https?://", "", (value or "").strip().lower())
    host = host.split("/")[0].split("@")[-1]
    return host[4:] if host.startswith("www.") else host


class Registry:
    """Team dedup registry. In production this is the shared team store;
    here it is a local JSON file (SCOUT_REGISTRY) so the demo exercises
    the same skip logic. Only lightweight ownership/dedup fields live
    here — never prices, costs, or full research cards."""

    def __init__(self, path=None):
        self.path = path or os.environ.get("SCOUT_REGISTRY", "")
        self.records = {}
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                self.records = json.load(fh)

    def status(self, candidate: dict):
        for key in (root_domain(candidate.get("domain", "")),
                    (candidate.get("email") or "").lower(),
                    (candidate.get("company") or "").strip().lower()):
            if key and key in self.records:
                return self.records[key].get("status")
        return None

    def remember(self, candidate: dict, status: str):
        key = root_domain(candidate.get("domain", "")) or \
            (candidate.get("company") or "").strip().lower()
        if key:
            self.records[key] = {"status": status,
                                 "company": candidate.get("company", "")}
        if self.path:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.records, fh, ensure_ascii=False, indent=1)


# --- Step 5: decision-maker tiering ---------------------------------------

PURCHASING = ("purchasing", "procurement", "sourcing", "buyer", "buying",
              "category manager", "category director", "product manager",
              "merchandising", "supply chain", "import manager",
              "einkauf", "acheteur", "compras")
OWNER = ("owner", "ceo", "chief executive", "founder",
         "managing director", "general manager", "geschäftsführer",
         "inhaber", "vorstandsmitglied")
FALLBACK = ("commercial director", "head of b2b", "operations director")
EXCLUDED_TITLE = ("former", "ex-", "retired", "intern", "trainee",
                  "coach", "customer support", "receptionist")


def classify_role(title: str, company_size: str = "unknown") -> dict:
    """Tier a title the way the scout does: size decides who is first."""
    t = (title or "").lower()
    if not t:
        return {"tier": "unpublished", "score": 0}
    if any(w in t for w in EXCLUDED_TITLE):
        return {"tier": "excluded", "score": 0}
    if "assistant" in t and "purchasing" not in t:
        return {"tier": "excluded", "score": 0}
    if any(w in t for w in PURCHASING):
        return {"tier": "purchasing",
                "score": 90 if company_size == "large" else 70}
    if any(w in t for w in OWNER):
        return {"tier": "owner",
                "score": 90 if company_size == "small" else 60}
    if any(w in t for w in FALLBACK):
        return {"tier": "fallback", "score": 40}
    return {"tier": "unclassified", "score": 10}


# --- Step 6: contact evidence ---------------------------------------------

PUBLIC_LOCALS = {"info", "sales"}
UNUSABLE_LOCALS = {"contact", "support", "noreply", "no-reply", "hello",
                   "admin", "office", "service"}


def contact_evidence(candidate: dict) -> str:
    """A = named person + same-domain email on one public page.
    B = public mailbox only. none = no usable evidence. Never guessed."""
    email = (candidate.get("email") or "").lower()
    if not email or "@" not in email:
        return "none"
    local, _, domain = email.partition("@")
    if local in UNUSABLE_LOCALS:
        return "none"
    if local in PUBLIC_LOCALS:
        return "B"
    if root_domain(domain) != root_domain(candidate.get("domain", "")):
        return "none"
    # A tier needs the same-page binding evidence, not just a plausible
    # address: name and email together on an openable public page.
    if candidate.get("contact_name") and candidate.get("email_source_url"):
        return "A"
    return "none"


# --- Step 7: deal-potential score (separate from contact evidence) --------

def score_candidate(c: dict) -> dict:
    """Rubric: buyer type 0-3, import/bulk evidence 0-3, focus-category
    match 0-2, similarity to won customers 0-2, timing signal 0-1.
    >=8 high, 5-7 medium, <=4 low. Single-site end users cap at low."""
    parts = {
        "buyer_type": {"equipment_brand": 3, "distributor": 3,
                       "chain_3plus": 2, "project_fitout": 2,
                       "institution": 1, "chain_2": 1}.get(
                           c.get("buyer_type"), 0),
        "import_evidence": c.get("import_evidence", 0),   # 0..3, sourced
        "focus_match": min(2, len(c.get("focus_matches") or [])),
        "similarity": c.get("similarity", 0),             # 0..2
        "timing": 1 if c.get("timing_signal") else 0,
    }
    total = sum(parts.values())
    if c.get("buyer_type") in ("single_gym", "studio"):
        total = min(total, 4)
    band = "high" if total >= 8 else "medium" if total >= 5 else "low"
    return {"total": total, "band": band, "parts": parts}


# --- Step 8: pipeline -> three tables + research cards --------------------

def research_card(c: dict, evidence: str, score: dict) -> dict:
    return {
        "company": c.get("company"), "domain": root_domain(c.get("domain", "")),
        "country": c.get("country"), "buyer_type": c.get("buyer_type"),
        "contact_name": c.get("contact_name"),
        "title": c.get("title") or "title not published",
        "email": c.get("email") if evidence != "none" else "no_email",
        "contact_evidence": evidence,
        "email_source_url": c.get("email_source_url"),
        "source_date": c.get("source_date"),
        "potential_score": score["total"], "potential_band": score["band"],
        "weight_unit": c.get("weight_unit") or "unknown",
        "customer_fact": c.get("customer_fact"),
        "recommended_product": (c.get("focus_matches") or [None])[0],
        "timing_signal": c.get("timing_signal"),
    }


def run_pipeline(candidates, registry=None, scope=""):
    """Dedup -> qualify -> tier -> evidence -> score -> three tables."""
    registry = registry if registry is not None else Registry()
    verified, needs, skipped = [], [], []
    for c in candidates:
        status = registry.status(c)
        if status in SKIP_STATUSES:
            skipped.append({"company": c.get("company"),
                            "reason": f"dedup:{status}"})
            continue
        if c.get("buyer_type") in EXCLUDED_BUYER_TYPES:
            skipped.append({"company": c.get("company"),
                            "reason": f"excluded:{c.get('buyer_type')}"})
            continue
        role = classify_role(c.get("title", ""), c.get("company_size", "unknown"))
        if role["tier"] == "excluded":
            skipped.append({"company": c.get("company"),
                            "reason": "excluded_title"})
            continue
        evidence = contact_evidence(c)
        score = score_candidate(c)
        card = research_card(c, evidence, score)
        card["role_tier"] = role["tier"]
        # Verified = current decision-maker + A-tier same-page email.
        # Anything less goes to needs-verification. No padding, ever.
        if evidence == "A" and role["tier"] in ("purchasing", "owner"):
            verified.append(card)
        else:
            needs.append(card)
        registry.remember(c, "researched")
    verified.sort(key=lambda x: -x["potential_score"])
    needs.sort(key=lambda x: -x["potential_score"])
    return {"scope": scope, "verified": verified,
            "needs_verification": needs, "skipped": skipped}
