"""GitHub Profile Audit: remote MCP connector for Claude (claude.ai web, desktop, mobile).

Users add the connector URL once (Customize -> Connectors -> Add custom connector) and ask
"audit my GitHub". The server holds its own GitHub token, so users need no token, no
install and no copy-paste, and get the full audit including the activity trend.

It runs the exact same code as the Claude plugin (plugins/.../scripts/audit.py).

Run locally:   GITHUB_TOKEN=ghp_xxx uvicorn server.app:app --port 8000
Deploy:        see render.yaml (one-click "Deploy to Render" button in README)
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/github-profile-audit/skills/github-profile-audit/scripts"))
import audit  # noqa: E402
from paste import AuditError  # noqa: E402

CACHE_SECONDS = int(os.environ.get("AUDIT_CACHE_SECONDS", "1800"))       # same user within 30 min -> cached
MAX_AUDITS_PER_HOUR = int(os.environ.get("MAX_AUDITS_PER_HOUR", "600"))   # protects the server's token
MAX_COMPARE = 5

REPORT_GUIDE = """You are using GitHub Profile Audit: ML models trained on 20,934 real developers.

How to answer:
1. Call audit_github_profile with the username (a profile URL or @name is fine). To compare
   2-5 people, call compare_github_profiles.
2. Write the report ONLY from the returned data. Never invent numbers, repos or activity.
   Use repo_checks.missing_counts for totals (the repo-name lists are capped). Explain drivers only as
   the result's how_to_read field describes (e.g. a repo count listed as raising risk means "too few");
   never invent other reasons. Never suggest changing signals with controllable=false (account age,
   hireable flag).
   Format:
   ## GitHub Visibility Audit: @username
   **Visibility risk: HIGH/MEDIUM/LOW** (all class probabilities) · Actual today: N followers · N stars (band)
   ### What's driving it: raising-risk signals (controllable first), then what's working, with values
   ### Activity trend: ACTIVE / AT RISK (chance of slowing down): last year's active days, PRs, reviews.
       Present it as an early-warning signal, never as a judgement of the person. The trend model sees
       only the PREVIOUS year's activity: explain it with activity_trend's own drivers, never with this
       year's numbers or the change between years.
   ### Repo health: 3-5 bullets with numbers and the repo names from repo_checks
   ### Fix plan (ranked): a table of at most 7 actions (# | Action | Evidence | Effort), ranked by
       impact over effort, each citing a number or named repo
   ### Rewrites: a new bio (160 characters or less), and descriptions for up to 3 repos missing one
   End with: "Models trained on 20,934 GitHub developers. Visibility: 69% on its test set, 59% on fresh
   random developers. Activity trend catches 63% of slowdowns. Associations, not guarantees."
3. If legacy_visibility is true, explain that the visibility comes from past work and is at risk while
   the account is dormant. Mention any warnings briefly.
4. Never give advice on uncontrollable signals (account age), and never suggest fake activity,
   follow-for-follow, buying stars or commit bots. Good actions include adding licenses, topics,
   descriptions and demo links; pinning the best 4-6 repos; a profile README; a bio of role + stack +
   goal; gists for useful snippets; regular small contributions; PRs and reviews on projects they use.
5. Do not screen, rank or reject people for hiring: the models measure visibility signals, not skill.
   If asked to, explain this and decline that part.
6. On an error, relay the message plainly; for "not_found" ask the user to check the spelling."""

mcp = MCPServer(
    name="GitHub Profile Audit",
    instructions=REPORT_GUIDE,
    website_url="https://github.com/tashok7003/github-profile-audit",
    version=__import__("json").loads((ROOT / "plugins/github-profile-audit/.claude-plugin/plugin.json")
                                      .read_text())["version"],
)

_cache: OrderedDict = OrderedDict()
_calls: deque = deque()
_lock = threading.Lock()


def _rate_ok() -> bool:
    now = time.time()
    with _lock:
        while _calls and now - _calls[0] > 3600:
            _calls.popleft()
        if len(_calls) >= MAX_AUDITS_PER_HOUR:
            return False
        _calls.append(now)
        return True


def _audit(username: str) -> dict:
    try:
        login = audit.clean_username_or_raise(username).lower()
    except AuditError as e:
        return {"error": e.message, "error_type": e.kind}
    now = time.time()
    with _lock:
        hit = _cache.get(login)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    if not _rate_ok():
        return {"error": "the audit service is busy (hourly limit reached); please try again later",
                "error_type": "rate_limit"}
    try:
        result = audit.audit_user(login)
        result["service_version"] = f"{PLUGIN_VERSION} ({COMMIT})"
    except AuditError as e:
        result = {"error": e.message, "error_type": e.kind}
        if e.kind == "blocked":
            result["error"] = "the audit service could not reach GitHub right now; please try again later"
    except Exception:                                   # never leak internals or the token
        result = {"error": "unexpected error while auditing this profile", "error_type": "server_error"}
    if "error" not in result or result.get("error_type") == "not_found":
        with _lock:
            _cache[login] = (now, result)
            _cache.move_to_end(login)
            while len(_cache) > 2000:
                _cache.popitem(last=False)
    return result


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)


@mcp.tool(
    title="Audit a GitHub profile",
    description=("Audit one GitHub profile with ML models trained on 20,934 developers. Returns visibility "
                 "risk (will the developer and their work go unnoticed?), the signals driving it, the "
                 "activity trend (is their contribution pace slowing?), repo health with named repos, and "
                 "profile fields. Use it whenever someone asks to review, audit, score or improve a GitHub "
                 "profile. Accepts a username, @name or profile URL."),
    annotations=READ_ONLY,
)
def audit_github_profile(username: str) -> dict:
    return _audit(username)


@mcp.tool(
    title="Compare GitHub profiles",
    description=(f"Audit 2-{MAX_COMPARE} GitHub profiles and return each result, e.g. to compare a user "
                 "with peers or track several team members' public visibility. Not for hiring decisions."),
    annotations=READ_ONLY,
)
def compare_github_profiles(usernames: list[str]) -> dict:
    names = [u for u in dict.fromkeys(usernames) if u and u.strip()][:MAX_COMPARE]
    return {"profiles": {u: _audit(u) for u in names},
            "note": f"At most {MAX_COMPARE} profiles per comparison." if len(usernames) > MAX_COMPARE else ""}


PLUGIN_VERSION = __import__("json").loads(
    (ROOT / "plugins/github-profile-audit/.claude-plugin/plugin.json").read_text())["version"]
COMMIT = (os.environ.get("RENDER_GIT_COMMIT") or "local")[:7]          # set by Render on each deploy


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "version": PLUGIN_VERSION, "commit": COMMIT,
                         "token_configured": bool(audit.find_token())})


@mcp.custom_route("/", methods=["GET"])
async def home(request: Request) -> JSONResponse:
    return JSONResponse({
        "name": "GitHub Profile Audit connector for Claude",
        "connector_url": str(request.base_url).rstrip("/").replace("http://", "https://") + "/mcp",
        "how_to_add": "Claude -> Customize -> Connectors -> Add custom connector -> paste the connector_url",
        "source": "https://github.com/tashok7003/github-profile-audit",
    })


# Public server: DNS-rebinding protection is for servers on localhost, so it is off here.
_mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


async def app(scope, receive, send):
    """ASGI entry point.

    This server is stateless and answers every request with JSON, so it has no event stream to
    offer: GET and DELETE on /mcp get 405, as the MCP Streamable HTTP spec allows. Without this,
    a GET opens a stream that never sends anything, and a client probing the server can time out
    and wrongly fall back to an OAuth sign-in flow.
    """
    if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp" and scope["method"] in ("GET", "DELETE"):
        await send({"type": "http.response.start", "status": 405,
                    "headers": [(b"allow", b"POST"), (b"content-type", b"application/json")]})
        await send({"type": "http.response.body",
                    "body": b'{"error":"This MCP endpoint accepts POST requests only."}'})
        return
    await _mcp_app(scope, receive, send)
