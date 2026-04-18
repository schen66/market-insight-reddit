# market-insight-reddit

Reddit-facing portion of a personal market research tool I use to inform the
design of a stair-climbing smart wheelchair I'm building for the overseas market.

This repository is a **source-code link for Reddit's Developer Support review**.
It contains only the Reddit API usage. The surrounding analysis and reporting
modules (which do not touch Reddit) are intentionally not included — only what's
relevant for reviewers to verify API behavior lives here.

---

## What this tool does

A single Python script (`reddit_scraper.py`, ~190 lines) that:

1. Accepts a list of subreddits and search queries from the command line.
2. For each `(subreddit, query)` pair, calls `subreddit.search(query)` via PRAW
   to retrieve publicly visible submissions.
3. For each returned submission, calls `submission.comments.replace_more(limit=0)`
   and iterates over the **top-level comments only** (no deeper thread walking,
   no "load more" expansion).
4. Normalizes each submission/comment into a `{id, url, author, timestamp, text,
   score, ...}` record and writes a single JSON file to `data/`.

That's the entire Reddit-side behavior. The downstream analysis (theme
clustering, pain-point extraction, Markdown report generation) operates on the
JSON file locally and never touches Reddit again.

## What this tool does NOT do

- Does **not** post, comment, upvote, downvote, or send DMs.
- Does **not** access private subreddits, user inboxes, or any
  authenticated-only endpoint.
- Does **not** run on a cron or continuously scrape. It is invoked manually
  per research session.
- Does **not** collect or retain any personally identifiable information
  beyond public Reddit display names attached to public posts.
- Does **not** redistribute, resell, or republish any collected text. Output
  is consumed only by me to inform an internal product requirements document.

The PRAW client is set to `reddit.read_only = True` at construction, as a
belt-and-suspenders guarantee that no write operation can occur even by
mistake (see [line ~85 of `reddit_scraper.py`](reddit_scraper.py)).

## Subreddits used

Only public, topical communities related to wheelchair use and disability:

- r/wheelchairs
- r/disability
- r/SpinalCordInjuries
- r/MultipleSclerosis
- r/ALS
- r/Cerebralpalsy
- r/MuscularDystrophy
- r/Caregivers
- r/Accessibility

Queries are wheelchair brand names and model names (Scewo, Whill, Permobil,
TopChair, Genny, Invacare, Pride, etc.).

## Volume profile

- **Per session**: 50–200 API calls (rate-limited naturally by PRAW).
- **Sessions**: 1–2 per week during active product research, zero otherwise.
- Well under any published PRAW/Reddit API rate limit.

## Why not Devvit?

Devvit targets apps that run inside subreddits and interact with Reddit users
(custom post types, mod tools, community automation). This tool is a local
research script that reads public data to produce a Markdown document consumed
off-Reddit, for a non-Reddit audience (the product design work for my
wheelchair). Devvit has no execution model for local batch analysis of public
data by an external party.

## Running it

```bash
python -m venv .venv
source .venv/Scripts/activate  # or .venv/bin/activate on macOS/Linux
pip install -r requirements.txt

cp .env.example .env
# fill in REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET / REDDIT_USER_AGENT
# from an approved Reddit script-type API app

python reddit_scraper.py \
    --subreddit wheelchairs --subreddit disability \
    --query "Scewo Bro" --query "Whill" \
    --product "wheelchair-research-scewo-whill" \
    --limit 200
```

Output lands in `data/reddit-<slug>-<YYYY-MM-DD>.json`.

## License

Personal research code. Not intended for redistribution or commercial use.
Follows Reddit's Responsible Builder Policy and Developer Terms.
