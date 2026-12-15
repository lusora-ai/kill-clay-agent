"""Agent brain: one iMessage in, scout research cards out.

Keiki hosts the iMessage line and delivers each turn here (external
harness / webhook). Transport-agnostic: text in, reply text out.

The reply follows the scout's delivery format: scope line first, then
the verified research cards (the only list cleared for outreach
drafting), then counts for needs-verification and skipped. The scout
never writes outreach and never sends — drafting happens only after
the human confirms the list.
"""
from monid_client import find_leads

DEFAULT_QUERY = "gym equipment distributors importing strength gear"


def _card(i, c):
    lines = [f"{i}. {c['company']} ({c.get('country') or '?'}, "
             f"{c.get('buyer_type')}) — potential {c['potential_score']} "
             f"({c['potential_band']}), contact evidence "
             f"{c['contact_evidence']}"]
    if c.get("contact_name"):
        lines.append(f"   {c['contact_name']}, {c['title']}")
    lines.append(f"   {c['email']}  ·  source: {c.get('email_source_url')} "
                 f"({c.get('source_date')})")
    if c.get("customer_fact"):
        lines.append(f"   Fact: {c['customer_fact']}")
    if c.get("timing_signal"):
        lines.append(f"   Why now: {c['timing_signal']}")
    if c.get("recommended_product"):
        lines.append(f"   One-product angle: {c['recommended_product']} "
                     f"(weight unit: {c['weight_unit']})")
    return lines


def format_result(result: dict) -> str:
    lines = [result["scope"], f"({result['mode']} mode)"]
    verified = result["verified"]
    if verified:
        lines.append(f"\nVerified — cleared for outreach drafting "
                     f"({len(verified)}):")
        for i, c in enumerate(verified, 1):
            lines += _card(i, c)
    else:
        lines.append("\nVerified: none this batch. Not padding the list — "
                     "unverified leads never enter it.")
    needs = result["needs_verification"]
    if needs:
        lines.append(f"\nNeeds verification ({len(needs)}) — public "
                     f"mailbox or missing evidence, human eyeball only:")
        for i, c in enumerate(needs, 1):
            lines += _card(i, c)
    skipped = result["skipped"]
    if skipped:
        reasons = ", ".join(f"{s['company']} [{s['reason']}]"
                            for s in skipped)
        lines.append(f"\nSkipped ({len(skipped)}, counted only): {reasons}")
    lines.append("\nConfirm the verified list and I'll hand the research "
                 "cards over for outreach drafting. I don't send anything.")
    return "\n".join(lines)


def handle_message(text: str) -> str:
    text = (text or "").strip()
    if not text or text.lower() in {"hi", "hello", "hey"}:
        return ("I kill your Clay/LinkedIn subscription. Text me a market, "
                f"e.g. \"{DEFAULT_QUERY}\", and I'll scout it: dedup first, "
                "lock the current decision-maker, evidence-tier every "
                "contact, and reply with research cards — never padded, "
                "never guessed emails.")
    return format_result(find_leads(text))


if __name__ == "__main__":
    import sys
    print(handle_message(" ".join(sys.argv[1:]) or DEFAULT_QUERY))
