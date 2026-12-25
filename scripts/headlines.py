"""Fetch public RSS/Atom headlines; retain each section independently on failure."""
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

FEEDS = {
    "fashion": {
        "vogue": "https://www.vogue.com/feed/rss",
        "wwd": "https://wwd.com/feed/",
        "highsnobiety": "https://www.highsnobiety.com/feed/",
    },
    "rap": {
        "hiphopdx": "https://hiphopdx.com/rss/news.xml",
        "complex": "https://www.complex.com/music/rss",
        "xxl": "https://www.xxlmag.com/feed/",
        "pitchfork": "https://pitchfork.com/feed/feed-news/rss",
    },
}


def timestamp(value):
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            dt = parse(value)
            if not dt.tzinfo:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except (ValueError, TypeError, OverflowError):
            pass
    return 0


def parse_feed(name, xml):
    root = ET.fromstring(xml)
    rows = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        fields = {}
        for node in item:
            key = node.tag.split("}")[-1]
            if key == "link" and node.get("rel", "alternate") != "alternate":
                continue
            fields[key] = (node.get("href") or node.text or "").strip()
        title = " ".join(re.sub("<[^>]+>", "", unescape(fields.get("title", ""))).split())
        link = fields.get("link", "")
        date = next((fields[k] for k in ("pubDate", "published", "updated", "date") if k in fields), "")
        if title and urlparse(link).scheme in ("http", "https") and urlparse(link).hostname:
            rows.append((timestamp(date), [name, title[:300], link]))
    return rows


def pull(pair):
    name, url = pair
    try:
        req = Request(url, headers={"User-Agent": "IV-Vestiaire/1.0 (RSS reader)"})
        with urlopen(req, timeout=15) as response:
            rows = parse_feed(name, response.read(5000000))
        print(name, len(rows), "items")
        return rows
    except Exception as exc:
        print(f"::warning::{name} unavailable ({type(exc).__name__})")
        return []


def select(rows):
    seen, items = set(), []
    for _, row in sorted(rows, key=lambda x: x[0], reverse=True):
        title = row[1].casefold()
        if title in seen or row[2] in seen:
            continue
        seen.update((title, row[2]))
        items.append(row)
        if len(items) == 14:
            break
    return items


def main():
    path = Path("headlines.json")
    data = json.loads(path.read_text()) if path.exists() else {}
    now = datetime.now(timezone.utc)
    successes = 0
    with ThreadPoolExecutor(max_workers=7) as pool:
        tasks = {key: [pool.submit(pull, pair) for pair in sources.items()]
                 for key, sources in FEEDS.items()}
        for key, jobs in tasks.items():
            items = select(row for job in jobs for row in job.result()
                           if -86400 <= now.timestamp() - row[0] <= 14 * 86400)
            if items:
                data[key] = {"updated": now.isoformat(), "items": items}
                successes += 1
            else:
                print(f"::warning::No recent {key} headlines, keeping previous section")
    if not successes:
        raise SystemExit("No feeds refreshed")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
