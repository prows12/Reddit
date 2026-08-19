#!/usr/bin/env python3
import argparse
import csv
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


GRAPHQL_URL = "https://leetcode.com/graphql"


QUERY = r"""
query problemsetQuestionList($categorySlug: String, $limit: Int, $skip: Int, $filters: QuestionListFilterInput) {
  problemsetQuestionList: questionList(
    categorySlug: $categorySlug
    limit: $limit
    skip: $skip
    filters: $filters
  ) {
    total: totalNum
    questions: data {
      acRate
      difficulty
      freqBar
      frontendQuestionId: questionFrontendId
      isFavor
      paidOnly: isPaidOnly
      status
      title
      titleSlug
      topicTags {
        name
        id
        slug
      }
      hasSolution
      hasVideoSolution
    }
  }
}
""".strip()


def _http_post_json(url: str, body: Dict[str, Any], headers: Dict[str, str], timeout_s: int = 30) -> Dict[str, Any]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        resp_bytes = resp.read()
        return json.loads(resp_bytes.decode("utf-8"))


def graphql_request(
    *,
    category_slug: str,
    skip: int,
    limit: int,
    filters: Dict[str, Any],
    max_retries: int = 5,
    timeout_s: int = 30,
    sleep_ms: int = 400,
) -> Dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; leetcode-crawler/1.0; +https://leetcode.com/)",
        "Referer": "https://leetcode.com/",
        "Origin": "https://leetcode.com",
    }
    payload = {
        "query": QUERY,
        "operationName": "problemsetQuestionList",
        "variables": {
            "categorySlug": category_slug,
            "skip": skip,
            "limit": limit,
            "filters": filters,
        },
    }

    last_err: Optional[BaseException] = None
    for attempt in range(max_retries):
        # Gentle jitter to reduce burstiness.
        if attempt > 0:
            time.sleep((sleep_ms / 1000.0) * (1 + random.random() * 0.75))
        try:
            return _http_post_json(GRAPHQL_URL, payload, headers=headers, timeout_s=timeout_s)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            last_err = e
            # Backoff.
            backoff_s = (2 ** attempt) * (sleep_ms / 1000.0)
            time.sleep(backoff_s)

    # Re-raise last error if all retries failed.
    if last_err is not None:
        raise last_err
    raise RuntimeError("graphql_request failed without exception")


def question_to_flat(q: Dict[str, Any]) -> Dict[str, Any]:
    tags = q.get("topicTags") or []
    url = f"https://leetcode.com/problems/{q.get('titleSlug')}/"
    return {
        "questionFrontendId": q.get("frontendQuestionId"),
        "title": q.get("title"),
        "titleSlug": q.get("titleSlug"),
        "url": url,
        "difficulty": q.get("difficulty"),
        "tags": [t.get("name") for t in tags if t.get("name")],
        "tags_slugs": [t.get("slug") for t in tags if t.get("slug")],
        "tags_ids": [t.get("id") for t in tags if t.get("id")],
        "hasSolution": q.get("hasSolution"),
        "hasVideoSolution": q.get("hasVideoSolution"),
        "paidOnly": q.get("paidOnly"),
        "status": q.get("status"),
        "acRate": q.get("acRate"),
    }


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def write_json(path: str, obj: Any) -> None:
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def write_csv_by_topic(path: str, by_topic: Dict[str, List[Dict[str, Any]]]) -> None:
    # Deterministic ordering
    topics = sorted(by_topic.keys(), key=lambda x: x.lower())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["topic", "count", "difficulty_breakdown", "question_frontend_ids"])
        for topic in topics:
            items = by_topic[topic]
            count = len(items)
            # Difficulty breakdown
            diff_map: Dict[str, int] = {}
            ids: List[str] = []
            for it in items:
                diff = it.get("difficulty") or ""
                diff_map[diff] = diff_map.get(diff, 0) + 1
                ids.append(str(it.get("questionFrontendId")))
            diff_breakdown = ";".join([f"{k}:{v}" for k, v in sorted(diff_map.items(), key=lambda kv: kv[0].lower())])
            w.writerow([topic, count, diff_breakdown, ",".join(ids)])


def fetch_all_questions(
    *,
    category_slug: str,
    page_limit: int,
    sleep_ms: int,
    out_dir: str,
    cache_dir: Optional[str],
    max_pages: Optional[int],
    filters: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, List[Dict[str, Any]]], Dict[str, int]]:
    ensure_dir(out_dir)
    if cache_dir is not None:
        ensure_dir(cache_dir)

    all_questions: List[Dict[str, Any]] = []
    by_topic: Dict[str, List[Dict[str, Any]]] = {}
    topic_count: Dict[str, int] = {}

    total = None
    skip = 0
    page_idx = 0

    while True:
        if max_pages is not None and page_idx >= max_pages:
            break

        cache_path = None
        if cache_dir is not None:
            cache_path = os.path.join(cache_dir, f"page_skip_{skip}_limit_{page_limit}.json")
            if os.path.exists(cache_path):
                with open(cache_path, "r", encoding="utf-8") as f:
                    page_data = json.load(f)
            else:
                page_data = graphql_request(
                    category_slug=category_slug,
                    skip=skip,
                    limit=page_limit,
                    filters=filters,
                    sleep_ms=sleep_ms,
                )
                write_json(cache_path, page_data)
        else:
            page_data = graphql_request(
                category_slug=category_slug,
                skip=skip,
                limit=page_limit,
                filters=filters,
                sleep_ms=sleep_ms,
            )

        if "errors" in page_data and page_data["errors"]:
            raise RuntimeError(f"GraphQL returned errors (skip={skip}): {page_data['errors']}")

        ql = (page_data.get("data") or {}).get("problemsetQuestionList") or {}
        if total is None:
            total = ql.get("total")
            if total is None:
                raise RuntimeError("GraphQL response did not include total")

        questions = ql.get("questions") or []
        if not questions:
            break

        flat = [question_to_flat(q) for q in questions]
        all_questions.extend(flat)

        for it, q in zip(flat, questions):
            tags = it.get("tags") or []
            if not tags:
                tags = ["Uncategorized"]
            for tag in tags:
                by_topic.setdefault(tag, []).append(it)
                topic_count[tag] = topic_count.get(tag, 0) + 1

        skip += len(questions)
        page_idx += 1

        # Stop when we've reached total.
        if total is not None and skip >= total:
            break

        # Polite pacing
        time.sleep(sleep_ms / 1000.0)

    # De-duplicate within each topic (a question can appear in multiple tags but should not repeat within the same tag/page).
    # We'll keep first occurrence by questionFrontendId+titleSlug.
    for topic, items in list(by_topic.items()):
        seen = set()
        deduped = []
        for it in items:
            key = (it.get("questionFrontendId"), it.get("titleSlug"))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(it)
        by_topic[topic] = deduped

    # Recompute topic_count from deduped lists to ensure accuracy.
    for topic in list(topic_count.keys()):
        topic_count.pop(topic, None)
    for topic, items in by_topic.items():
        topic_count[topic] = len(items)

    return all_questions, by_topic, topic_count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="output")
    ap.add_argument("--category-slug", default="algorithms", help="LeetCode problemset categorySlug (e.g. algorithms)")
    ap.add_argument("--page-limit", type=int, default=100, help="GraphQL page size (limit)")
    ap.add_argument("--sleep-ms", type=int, default=400, help="Base delay between requests")
    ap.add_argument("--cache-dir", default=None, help="Enable caching (directory). Use a stable path to avoid re-downloading.")
    ap.add_argument("--max-pages", type=int, default=None, help="For testing only: cap number of pages fetched.")
    ap.add_argument("--filters", default="{}", help="JSON string for QuestionListFilterInput (default: {})")
    args = ap.parse_args()

    try:
        filters = json.loads(args.filters) if args.filters else {}
    except json.JSONDecodeError as e:
        print(f"--filters must be valid JSON: {e}", file=sys.stderr)
        return 2

    cache_dir = args.cache_dir
    out_dir = args.out_dir
    ensure_dir(out_dir)

    all_questions, by_topic, topic_count = fetch_all_questions(
        category_slug=args.category_slug,
        page_limit=args.page_limit,
        sleep_ms=args.sleep_ms,
        out_dir=out_dir,
        cache_dir=cache_dir,
        max_pages=args.max_pages,
        filters=filters,
    )

    # Write outputs
    write_json(os.path.join(out_dir, "problems_flat.json"), all_questions)
    write_json(os.path.join(out_dir, "by_topic.json"), by_topic)
    write_json(os.path.join(out_dir, "summary.json"), topic_count)
    write_csv_by_topic(os.path.join(out_dir, "by_topic.csv"), by_topic)

    # Also include total counts for quick checks.
    meta = {
        "categorySlug": args.category_slug,
        "total_questions_flat": len(all_questions),
        "unique_topics": len(by_topic),
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "A single question may belong to multiple topicTags; topic counts reflect per-topic membership (deduped per topic).",
    }
    write_json(os.path.join(out_dir, "meta.json"), meta)

    print(f"Done. Flat={len(all_questions)} topics={len(by_topic)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

