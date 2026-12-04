#!/usr/bin/env python3
"""Choose a reviewed official page and safely check reachability and topic text.

This does not turn page text into instructions or verify task-specific claims.
"""
import argparse
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CATALOG = ROOT / "manifests/official_sources.json"
MAX_BYTES = 256_000
MAX_AGE_DAYS = 90


class _Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.title = []
        self.text = []
        self.main_text = []
        self.article_text = []
        self.in_main = False
        self.in_article = False
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1
        if tag == "title":
            self.in_title = True
        if tag == "main":
            self.in_main = True
        if tag == "article":
            self.in_article = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.hidden:
            self.hidden -= 1
        if tag == "title":
            self.in_title = False
        if tag == "main":
            self.in_main = False
        if tag == "article":
            self.in_article = False

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)
            if self.in_main:
                self.main_text.append(data)
            if self.in_article:
                self.article_text.append(data)
            if self.in_title:
                self.title.append(data)


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        before = urllib.parse.urlparse(req.full_url)
        after = urllib.parse.urlparse(newurl)
        if (after.scheme != "https" or after.netloc != before.netloc or
                after.username or after.password):
            raise urllib.error.HTTPError(req.full_url, code, "cross-host redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request, timeout):
    return urllib.request.build_opener(_SameHostRedirect).open(request, timeout=timeout)


def select(query, sources, *, today=None, version_major=None):
    today = today or date.today()
    words = set(re.findall(r"[^\W_]+", query.casefold()))
    candidates = []
    for source in sources:
        if version_major is not None and source.get("version_major", version_major) != version_major:
            continue
        if not words.intersection(source["aliases"]):
            continue
        try:
            age = (today - date.fromisoformat(source["reviewed_at"])).days
        except (KeyError, ValueError, TypeError):
            continue
        if not 0 <= age <= MAX_AGE_DAYS:
            continue
        relevance = len(words.intersection(source["intent_terms"]))
        # Prefer a specific page only when its intent terms match.
        if source["intent_terms"] and not relevance:
            continue
        candidates.append((source["priority"] + relevance, source))
    if not candidates:
        return None
    return sorted(candidates, key=lambda x: (-x[0], x[1]["id"]))[0][1]


def verify(source, *, quote=None, opener=_open, timeout=8):
    if quote is not None and (not isinstance(quote, str) or
                              not 1 <= len(quote.strip()) <= 300):
        raise ValueError("quote must contain 1..300 characters")
    url = source["url"]
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("catalog source must use an HTTPS host")
    host = parsed.hostname.casefold()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("catalog source must use a public host")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("catalog source must use a reviewed domain name")
    result = {"id": source["id"], "url": url, "owner": source["owner"],
              "source_type": source["source_type"], "reviewed_at": source["reviewed_at"],
              "version_scope": source["version_scope"], "status": "unavailable",
              "claim_status": "unverified", "checked_at": None}
    if quote is not None:
        result["quote_status"] = "page_unavailable"
    request = urllib.request.Request(url, headers={"User-Agent": "BrickAITools/1.0 (official source check)",
                                                  "Accept": "text/html"})
    try:
        with opener(request, timeout=timeout) as response:
            final_url = response.geturl()
            final = urllib.parse.urlparse(final_url)
            if (final.scheme != "https" or final.netloc != parsed.netloc or
                    final.username or final.password):
                raise ValueError("unexpected final host")
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type.lower():
                raise ValueError("unexpected content type")
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("page too large")
            visible = _Visible()
            visible.feed(raw.decode("utf-8", errors="replace"))
            text = " ".join(" ".join(visible.article_text or visible.main_text or visible.text).split())
            if not text:
                raise ValueError("empty visible page")
            title = " ".join(" ".join(visible.title).split())[:180]
            topic_visible = source["topic"].casefold() in title.casefold()
            intent_visible = not source["intent_terms"] or any(
                term.casefold() in text.casefold() for term in source["intent_terms"])
            result.update(status="page_reachable" if topic_visible and intent_visible else "topic_mismatch",
                          checked_at=datetime.now(timezone.utc).isoformat(), title=title,
                          content_bytes=len(raw), final_url=final_url,
                          topic_visible=topic_visible, intent_visible=intent_visible,
                          last_modified=response.headers.get("Last-Modified"))
            if source.get("version_title_marker"):
                result["version_title_marker_found"] = (
                    source["version_title_marker"].casefold() in title.casefold())
            if quote is not None:
                needle = " ".join(quote.casefold().split())
                match = re.search(re.escape(needle), text, flags=re.I)
                result["quote_status"] = ("found_in_page" if match
                                          else "not_found_in_page")
                if match:
                    # Return adjacent wording so an agent can check negation,
                    # scope and caveats instead of treating a hit as a fact.
                    start = max(0, match.start() - 120)
                    end = min(len(text), match.end() + 200)
                    result["quote_context"] = text[start:end]
    except (urllib.error.URLError, OSError, TimeoutError, ValueError, UnicodeError) as exc:
        result["error_type"] = type(exc).__name__
    return result


def lookup(query, *, online=False, quote=None, sources=None, opener=_open, today=None):
    if quote is not None and (not isinstance(quote, str) or
                              not 1 <= len(quote.strip()) <= 300):
        raise ValueError("quote must contain 1..300 characters")
    sources = sources if sources is not None else json.loads(CATALOG.read_text(encoding="utf-8"))["sources"]
    source = select(query, sources, today=today)
    if source is None:
        return {"status": "no_reviewed_source", "query": query, "source": None,
                "note": "Search another primary source; do not fabricate a URL."}
    if online:
        checked = verify(source, quote=quote, opener=opener)
        return {"status": checked["status"], "query": query, "source": checked,
                "note": "Reachability and topic text do not prove a task claim or installed-version compatibility."}
    return {"status": "candidate_not_checked", "query": query,
            "source": {key: source[key] for key in ("id", "url", "owner", "source_type", "reviewed_at", "version_scope")},
            "note": "Run --online for a bounded page check; verify claims and version separately."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--quote", help="check whether normalized exact text appears on the opened page")
    args = parser.parse_args()
    try:
        print(json.dumps(lookup(args.query, online=args.online, quote=args.quote),
                         ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
