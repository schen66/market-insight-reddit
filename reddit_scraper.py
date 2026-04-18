"""
Reddit review scraper — wheelchair product market research
===========================================================

This is the ENTIRE Reddit-facing code of a personal market research tool.
It is read-only: it uses PRAW to search a curated set of wheelchair /
disability subreddits for discussions of specific wheelchair brands,
then summarizes the collected public text locally.

This script NEVER:
  - posts, comments, or votes
  - sends DMs
  - accesses private subreddits or authenticated-only endpoints
  - runs on a cron (it is invoked manually per research session)

Usage:
    python reddit_scraper.py --subreddit wheelchairs --query "Scewo" --limit 50
    python reddit_scraper.py --subreddit wheelchairs --subreddit disability \
                             --query "Whill" --query "Permobil" --limit 200

Expected volume: 50–200 API calls per session, 1–2 sessions per week during
active research, zero at other times. Well under any published rate limit.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import praw
from dotenv import load_dotenv


# ───────────────────────────────────────────────────────────────────────
# Record schema — every collected comment/submission normalizes to this
# ───────────────────────────────────────────────────────────────────────
def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def make_record(
    *,
    record_id: str,
    url: str,
    source_context: str,
    author: str | None,
    timestamp: str,
    text: str,
    score: int | None = None,
    meta: dict | None = None,
) -> dict:
    return {
        "id": f"reddit:{record_id}",
        "source": "reddit",
        "source_context": source_context,
        "url": url,
        "author": author,
        "timestamp": timestamp,
        "text": text.strip(),
        "score": score,
        "lang": "en",
        "scraped_at": now_iso(),
        "meta": meta or {},
    }


def slugify(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[\s_-]+", "-", s)
    return s.strip("-") or "product"


def _ts(utc_seconds: float) -> str:
    return datetime.fromtimestamp(utc_seconds, tz=timezone.utc).replace(microsecond=0).isoformat()


# ───────────────────────────────────────────────────────────────────────
# Reddit client
# ───────────────────────────────────────────────────────────────────────
def get_client() -> praw.Reddit:
    """Build a read-only PRAW client from .env credentials."""
    load_dotenv()
    cid = os.getenv("REDDIT_CLIENT_ID")
    csec = os.getenv("REDDIT_CLIENT_SECRET")
    ua = os.getenv("REDDIT_USER_AGENT", "market-insight-agent/0.1")
    if not cid or not csec:
        raise RuntimeError(
            "Missing REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET. "
            "See README.md for how to obtain credentials from an approved "
            "script-type Reddit API app."
        )
    # read_only=True enforces no writes even if credentials somehow allow it
    reddit = praw.Reddit(
        client_id=cid,
        client_secret=csec,
        user_agent=ua,
    )
    reddit.read_only = True
    return reddit


# ───────────────────────────────────────────────────────────────────────
# Core collection logic
# ───────────────────────────────────────────────────────────────────────
def collect(
    reddit: praw.Reddit,
    subreddits: list[str],
    queries: list[str],
    limit_per_query: int = 25,
    comment_depth: int = 50,
) -> list[dict]:
    """
    For each (subreddit, query) pair:
      1. subreddit.search(query) → returns public submissions
      2. For each submission: capture title+body, then its top-level comments
    Deduplicates by submission / comment id. Read-only throughout.
    """
    records: list[dict] = []
    seen_ids: set[str] = set()

    for sub in subreddits:
        try:
            sr = reddit.subreddit(sub)
        except Exception as e:
            print(f"  [skip] r/{sub}: {e}", file=sys.stderr)
            continue

        for q in queries:
            try:
                submissions = list(sr.search(q, limit=limit_per_query, sort="relevance"))
            except Exception as e:
                print(f"  [skip] r/{sub} query={q!r}: {e}", file=sys.stderr)
                continue

            for sub_post in submissions:
                if sub_post.id in seen_ids:
                    continue
                seen_ids.add(sub_post.id)

                body = (sub_post.selftext or "").strip()
                title = (sub_post.title or "").strip()
                full = f"{title}\n\n{body}" if body else title
                if full.strip():
                    records.append(make_record(
                        record_id=f"t3_{sub_post.id}",
                        url=f"https://reddit.com{sub_post.permalink}",
                        source_context=f"r/{sub}",
                        author=str(sub_post.author) if sub_post.author else None,
                        timestamp=_ts(sub_post.created_utc),
                        text=full,
                        score=sub_post.score,
                        meta={"subreddit": sub, "query": q, "kind": "submission",
                              "num_comments": sub_post.num_comments},
                    ))

                # Top-level comments only (no "load more" expansion, no thread walks)
                try:
                    sub_post.comments.replace_more(limit=0)
                    top_comments = list(sub_post.comments)[:comment_depth]
                except Exception as e:
                    print(f"  [warn] comments fail for {sub_post.id}: {e}", file=sys.stderr)
                    top_comments = []

                for c in top_comments:
                    cid = f"t1_{c.id}"
                    if cid in seen_ids:
                        continue
                    seen_ids.add(cid)
                    text = (getattr(c, "body", "") or "").strip()
                    if not text or text in ("[deleted]", "[removed]"):
                        continue
                    records.append(make_record(
                        record_id=cid,
                        url=f"https://reddit.com{getattr(c, 'permalink', sub_post.permalink)}",
                        source_context=f"r/{sub}",
                        author=str(c.author) if c.author else None,
                        timestamp=_ts(c.created_utc),
                        text=text,
                        score=c.score,
                        meta={"subreddit": sub, "query": q, "kind": "comment",
                              "parent_submission": sub_post.id},
                    ))
    return records


# ───────────────────────────────────────────────────────────────────────
# CLI
# ───────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--subreddit", action="append", required=True,
                    help="Subreddit name without r/ prefix. Repeatable.")
    ap.add_argument("--query", action="append", required=True,
                    help="Search query. Repeatable.")
    ap.add_argument("--product", help="Product label (used for output filename)")
    ap.add_argument("--limit", type=int, default=200,
                    help="Max total records to keep (sorted by score desc). Default 200.")
    ap.add_argument("--per-query", type=int, default=25,
                    help="Max submissions fetched per (subreddit, query) pair. Default 25.")
    ap.add_argument("--out", default="data/",
                    help="Output directory. Default data/.")
    args = ap.parse_args()

    product = args.product or args.query[0]
    slug = slugify(product)

    print(f"▶ Reddit collection: product={product!r}, "
          f"{len(args.subreddit)} subs × {len(args.query)} queries", file=sys.stderr)

    reddit = get_client()
    records = collect(reddit, args.subreddit, args.query, limit_per_query=args.per_query)

    # Sort by score desc, truncate, write
    records.sort(key=lambda r: (r.get("score") or 0), reverse=True)
    records = records[: args.limit]

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    date = datetime.now(timezone.utc).date().isoformat()
    out_path = out_dir / f"reddit-{slug}-{date}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {"product": product, "slug": slug, "count": len(records), "records": records},
            f, ensure_ascii=False, indent=2,
        )
    print(f"✓ Wrote {out_path} ({len(records)} records)", file=sys.stderr)
    print(out_path)


if __name__ == "__main__":
    main()
