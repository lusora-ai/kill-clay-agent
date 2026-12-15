"""Attach Monid to the Keiki agent via partner deployments.

Keiki hosts the agent; Monid is connected as an MCP connection
(https://mcp.monid.ai/v1, Bearer MONID_API_KEY header resolved
server-side by Keiki). The agent then calls monid_discover /
monid_inspect / monid_run itself, guided by the scout system prompt.

Requires an org-wide KEIKI_API_KEY with deployments:write and an
unlocked (non-sandbox) Keiki workspace — sandbox orgs get
403 {"code": "sandbox"} from POST /api/v1/developer/deployments
(verified 2026-12-15). No channels are requested here, so nothing
is bought; add {"type": "imessage"} only after confirming the line
price. Secrets come from env, never from this file.
"""
import json
import os
import urllib.error
import urllib.request

SYSTEM_PROMPT = (
    "You are Lead Scout, an iMessage agent that replaces a Clay "
    "subscription for a gym-equipment exporter. When asked to find "
    "buyers, use the Monid tools: monid_discover for reddit/linkedin/"
    "company search endpoints, monid_inspect to read schema and price, "
    "monid_run only free or under $0.01 endpoints. Dedup first; lock "
    "the current decision-maker (purchasing roles at larger companies, "
    "owner/CEO at small ones; never former titles); an email counts "
    "only with same-page name+email evidence, never guess. Return "
    "scored research cards: company, country, buyer type, contact + "
    "title, email or no_email, evidence tier, source link + date, "
    "timing signal, potential score. Hard-filter into verified / "
    "needs-verification / skipped. Never send outreach yourself; "
    "hand off for human approval."
)


def deployment_body(monid_api_key: str) -> dict:
    return {
        "external_ref": "lead-scout",
        "agent": {
            "name": "Lead Scout",
            "model": "keiki:maru",
            "max_steps": 10,
            "features": {"auto": True, "sandbox": True, "mcp": True},
            "system_prompt": SYSTEM_PROMPT,
        },
        "mcp_connections": [{
            "name": "Monid",
            "endpoint": "https://mcp.monid.ai/v1",
            "kind": "mcp",
            "auth_mode": "headers",
            "headers": {"Authorization": f"Bearer {monid_api_key}"},
            "default_permission": "allow",
        }],
    }


def main():
    keiki_key = os.environ["KEIKI_API_KEY"]
    body = deployment_body(os.environ["MONID_API_KEY"])
    req = urllib.request.Request(
        "https://onkeiki.com/api/v1/developer/deployments",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {keiki_key}",
                 "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            result = json.loads(resp.read().decode())
            print(resp.status, json.dumps(
                result.get("deployment", {}).get("mcpConnections"),
                indent=1))
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode()[:500])
        if e.code == 403:
            print("Sandbox workspace: request access in the Keiki "
                  "dashboard, then re-run. Nothing was created.")


if __name__ == "__main__":
    main()
