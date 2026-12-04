# Rutgers Schedule of Classes Archive

A saved copy of the course data behind the Rutgers [Schedule of Classes](https://classes.rutgers.edu/soc/), kept in case Rutgers stops serving older terms.

[RU Course Trends](https://github.com/dpat0103/ru-course-trends) is built from this archive.

Every file is stored exactly as Rutgers sent it: gzip-compressed JSON from `https://classes.rutgers.edu/soc/api/courses.json`. One file per term and campus.

## What's here

| | |
|---|---|
| Terms | Spring 2021 → Spring 2027 (winter, spring, summer, fall). Rutgers serves nothing before Spring 2021. |
| Campuses | `NB` New Brunswick, `NK` Newark, `CM` Camden |
| Files | 75 files, about 18 MB compressed (about 426 MB of JSON) |

```
data/
  NB/2026-9-fall.json.gz     <campus>/<year>-<term code>-<term name>.json.gz
  NK/...
  CM/...
manifest.json                what was saved: URL, ETag, SHA-256, course and section counts, fetch times
archive.py                   the fetcher (Python 3.10+, standard library only)
```

Term codes are Rutgers' own: `0` winter, `1` spring, `7` summer, `9` fall. File names sort in calendar order.

### What the data has

Each file is a list of courses. Each course has its sections, and each section has instructors, meeting times, buildings and rooms, the meeting mode (in person, online, hybrid), core codes, credits, final exam slot, prerequisites and special-permission rules.

It does **not** have enrollment counts, capacity or waitlists. The `openStatus` flag in past terms is a frozen snapshot from an unknown moment, so don't read it as demand.

## Updating

```powershell
python archive.py
```

This checks every term from 2019 to next year. A file is only rewritten when its content actually changes, so git history keeps every version Rutgers published. If Rutgers stops serving a term that's already saved, the file is kept and its manifest entry gets an `upstream_missing_since` date.

Useful options:

```powershell
python archive.py --from-year 2026          # only recent terms
python archive.py --campus NB               # one campus
python archive.py verify                    # check every file against the manifest
```

Good times to run it: during registration and add/drop, and once at the end of each term.

## Querying

[DuckDB](https://duckdb.org/) reads the compressed files directly:

```sql
SELECT courseString, title, len(sections) AS sections
FROM read_json_auto('data/NB/2026-9-fall.json.gz')
ORDER BY sections DESC
LIMIT 10;
```

## Tests

```powershell
python -m unittest discover -s tests -t .
```

## Source

The data belongs to Rutgers, The State University of New Jersey. This repo only keeps a copy of what Rutgers publishes publicly.
