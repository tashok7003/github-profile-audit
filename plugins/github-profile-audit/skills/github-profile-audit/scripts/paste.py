"""Paste mode: read GitHub API responses that the user copied from their browser.

Some environments (e.g. Claude Code on the web) block GitHub user data. The user can
still open the two public API URLs in a browser and paste the responses; this module
turns that text into exact model inputs, or explains what is wrong with the paste.

Accepted: one text containing the profile response and one or more repository-list
pages, in any order, optionally wrapped in code fences or surrounded by other text.
"""
from __future__ import annotations

import json
import re


class AuditError(Exception):
    """An error the user can act on. `kind` drives the advice shown by the skill."""

    def __init__(self, message: str, kind: str = "error", detail: str = ""):
        super().__init__(message)
        self.message, self.kind, self.detail = message, kind, detail


def api_urls(login: str) -> list:
    return [f"https://api.github.com/users/{login}",
            f"https://api.github.com/users/{login}/repos?per_page=100&type=owner&page=1"]


_JSON_START = re.compile(r'[\[{]\s*(?:"|\{|\[|\]|\})')   # "{"key..., "[{", "[]", "{}"


def _matching_end(text: str, start: int):
    """Index just past the bracket closing the one at `start`, or None if it never closes."""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return i + 1
    return None


def _json_values(text: str):
    """Yield every top-level JSON object/array in `text`, in order (prose and code fences are skipped)."""
    i = 0
    while True:
        m = _JSON_START.search(text, i)
        if not m:
            return
        start = m.start()
        end = _matching_end(text, start)
        if end is None:
            raise AuditError("the pasted JSON looks cut off. Copy the whole page again "
                             "(Ctrl+A, Ctrl+C in the browser tab)", "bad_paste")
        try:
            yield json.loads(text[start:end])
        except json.JSONDecodeError:
            pass                                  # bracketed text that isn't JSON: skip it
        i = end


def parse_paste(text: str, expected_login: str | None = None):
    """Return (profile, repos, warnings) from pasted API responses."""
    if not text or not text.strip():
        raise AuditError("nothing was pasted", "bad_paste")
    low = text.lower()
    if "<html" in low or "<!doctype" in low:
        raise AuditError("this looks like a GitHub web page, not the API response. Open the "
                         "api.github.com/users/... links (not github.com/...) and copy the text shown",
                         "bad_paste")

    profile, pages, warnings = None, [], []
    for val in _json_values(text):
        if isinstance(val, dict) and "message" in val and "login" not in val:
            msg = str(val["message"])
            if "rate limit" in msg.lower():
                raise AuditError("the pasted response is GitHub's rate-limit message; wait an hour "
                                 "or sign in to GitHub in that browser, then copy again", "rate_limit")
            if msg.lower() == "not found":
                raise AuditError("GitHub says this user was not found; check the spelling", "not_found")
            raise AuditError(f"the pasted response is a GitHub error: {msg}", "bad_paste")
        if isinstance(val, dict) and "login" in val and "created_at" in val:
            if profile is not None and profile.get("login", "").lower() != val["login"].lower():
                raise AuditError("two different profiles were pasted; paste one user at a time", "bad_paste")
            profile = val
        elif isinstance(val, list) and (not val or all(isinstance(r, dict) and "fork" in r for r in val)):
            pages.append(val)
        # anything else (nested values, unrelated JSON) is ignored

    if profile is None:
        hint = ""
        if re.search(r"^\s*login\s*[:\t]", text, re.M):
            hint = (" It looks like a browser's formatted JSON view was copied: in Firefox click "
                    "'Raw Data' (in Chrome untick 'Pretty-print' if shown), then copy again.")
        raise AuditError("no GitHub profile found in the paste. Include the response of "
                         "https://api.github.com/users/<username>." + hint, "bad_paste")
    if profile.get("type") != "User":
        raise AuditError("this is an organization or bot account, not a developer profile", "not_a_user")
    login = profile["login"]
    if expected_login and expected_login.lower() != login.lower():
        raise AuditError(f"the pasted profile is @{login}, not @{expected_login}", "bad_paste")

    repos, seen = [], set()
    for page in pages:
        for r in page:
            owner = (r.get("owner") or {}).get("login")
            if owner and owner.lower() != login.lower():
                raise AuditError(f"the pasted repositories belong to @{owner}, not @{login}", "bad_paste")
            key = r.get("id") or r.get("full_name") or r.get("name")
            if key not in seen:
                seen.add(key)
                repos.append(r)

    total = profile.get("public_repos") or 0
    if not pages:
        warnings.append("repository list not pasted: repo signals are missing, so the score is less reliable. "
                        f"Paste {api_urls(login)[1]} for a complete audit")
    elif len(repos) < total:
        nxt = len(repos) // 100 + 1
        warnings.append(f"only {len(repos)} of {total} repositories were pasted; counts are extrapolated. "
                        f"For exact results also paste page {nxt}: "
                        f"https://api.github.com/users/{login}/repos?per_page=100&type=owner&page={nxt}")
    return profile, (repos if pages else None), warnings
