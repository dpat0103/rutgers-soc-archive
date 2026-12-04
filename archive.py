"""Archive the Rutgers Schedule of Classes course data.

Rutgers serves one gzip-compressed JSON file per term and campus at
https://classes.rutgers.edu/soc/api/courses.json. This script saves every
file it can find, byte for byte as Rutgers sends it, under data/<campus>/,
and records what it saved in manifest.json.

A file is only rewritten when its decoded content changes, so git history
keeps every version Rutgers has published. If Rutgers stops serving a term
that is already archived, the saved file is kept and the manifest marks it.

Usage:
    python archive.py                 # fetch everything from 2019 to next year
    python archive.py --from-year 2026 --campus NB
    python archive.py verify          # check every saved file against the manifest
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

API = "https://classes.rutgers.edu/soc/api/courses.json"
CAMPUSES = ("NB", "NK", "CM")
TERMS = {0: "winter", 1: "spring", 7: "summer", 9: "fall"}
FIRST_YEAR = 2019
USER_AGENT = "rutgers-soc-archive/1.0"

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MANIFEST = ROOT / "manifest.json"


@dataclass
class Response:
    status: int
    body: bytes
    etag: str | None


Fetcher = Callable[[str], Response]


def key_for(campus: str, year: int, term: int) -> str:
    """Manifest key and path stem, chronological when sorted: NB/2026-9-fall."""
    return f"{campus}/{year}-{term}-{TERMS[term]}"


def http_fetch(url: str) -> Response:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return Response(response.status, response.read(), response.headers.get("ETag"))
    except urllib.error.HTTPError as error:
        return Response(error.code, b"", None)


def decode(body: bytes) -> tuple[bytes, bytes]:
    """Return (gzip bytes to store, decoded JSON bytes)."""
    if body[:2] == b"\x1f\x8b":
        return body, gzip.decompress(body)
    # Rutgers normally sends gzip; if it ever does not, compress it ourselves
    # with a fixed timestamp so identical content gives identical bytes.
    return gzip.compress(body, mtime=0), body


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_manifest() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"source": API, "files": {}}


def save_manifest(manifest: dict) -> None:
    manifest["files"] = dict(sorted(manifest["files"].items()))
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


def archive_one(
    manifest: dict, campus: str, year: int, term: int, fetch: Fetcher, data_dir: Path
) -> str:
    """Fetch one term/campus and update the manifest. Returns what happened."""
    key = key_for(campus, year, term)
    entry = manifest["files"].get(key)
    url = f"{API}?year={year}&term={term}&campus={campus}"

    response = fetch(url)
    if response.status != 200:
        return f"error {response.status}"

    stored, raw = decode(response.body)
    courses = json.loads(raw)
    if not isinstance(courses, list):
        return "error: unexpected JSON shape"

    if not courses:
        if entry and not entry.get("upstream_missing_since"):
            entry["upstream_missing_since"] = now()
            return "gone upstream (kept)"
        return "gone upstream (kept)" if entry else "not published"

    digest = hashlib.sha256(raw).hexdigest()
    if entry:
        entry.pop("upstream_missing_since", None)
        if entry["content_sha256"] == digest:
            return "unchanged"

    path = data_dir / f"{key}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(stored)

    timestamp = now()
    manifest["files"][key] = {
        "path": path.relative_to(data_dir.parent).as_posix(),
        "year": year,
        "term": term,
        "campus": campus,
        "url": url,
        "etag": response.etag,
        "content_sha256": digest,
        "gzip_bytes": len(stored),
        "json_bytes": len(raw),
        "courses": len(courses),
        "sections": sum(len(course.get("sections") or []) for course in courses),
        "first_fetched_at": entry["first_fetched_at"] if entry else timestamp,
        "updated_at": timestamp,
    }
    return "updated" if entry else "new"


def run(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    counts: dict[str, int] = {}
    for year in range(args.from_year, args.to_year + 1):
        for term in TERMS:
            for campus in args.campus:
                try:
                    result = archive_one(manifest, campus, year, term, http_fetch, DATA_DIR)
                except (OSError, ValueError) as error:  # network, gzip or JSON trouble
                    result = f"error: {error}"
                print(f"{key_for(campus, year, term):24} {result}", flush=True)
                label = "error" if result.startswith("error") else result
                counts[label] = counts.get(label, 0) + 1
                time.sleep(args.delay)
    manifest["last_run_at"] = now()
    save_manifest(manifest)
    print("\n" + ", ".join(f"{n} {label}" for label, n in sorted(counts.items())))
    return 1 if "error" in counts else 0


def verify(data_dir: Path = DATA_DIR) -> int:
    """Check that every manifest entry has a readable file with matching content."""
    manifest = load_manifest()
    problems = 0
    for key, entry in manifest["files"].items():
        path = data_dir.parent / entry["path"]
        try:
            raw = gzip.decompress(path.read_bytes())
            ok = hashlib.sha256(raw).hexdigest() == entry["content_sha256"]
            ok = ok and len(json.loads(raw)) == entry["courses"]
        except (OSError, ValueError):
            ok = False
        if not ok:
            problems += 1
            print(f"{key}: does not match the manifest")
    on_disk = {p.relative_to(data_dir.parent).as_posix() for p in data_dir.rglob("*.json.gz")}
    for path in sorted(on_disk - {e["path"] for e in manifest["files"].values()}):
        problems += 1
        print(f"{path}: not in the manifest")
    print(f"{len(manifest['files'])} files checked, {problems} problems")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=["fetch", "verify"], default="fetch")
    parser.add_argument("--from-year", type=int, default=FIRST_YEAR)
    parser.add_argument("--to-year", type=int, default=datetime.now().year + 1)
    parser.add_argument("--campus", nargs="+", choices=CAMPUSES, default=list(CAMPUSES))
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    args = parser.parse_args(argv)
    return verify() if args.command == "verify" else run(args)


if __name__ == "__main__":
    sys.exit(main())
