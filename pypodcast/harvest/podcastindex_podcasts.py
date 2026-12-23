"""Podcast catalog crawler — no API key, multiple free Apple/iTunes sources.

Sources (in order, each optional via ``--sources``):
  1. ``charts``  — iTunes top-podcasts RSS feed, swept over every
     country x genre combo (~100 per chart x 60+ genres x 50 countries).
  2. ``search``  — iTunes Search API by genre ID x a handful of seed terms.
  3. ``browse``  — Apple Podcasts genre top-list, swept over 30 countries.

All free, no auth. Deduped globally by iTunes collection ID (handled by the
engine via :attr:`id_field`), matching the original's shared ``seen`` set
across all three sources.

This doesn't fit a single offset/partition cursor: it's three independent
nested sweeps, each with its own indices and its own row shape, so
:meth:`fetch` is overridden directly. The cursor is
``{"stage": "charts"|"search"|"browse"|"done", ...stage indices}``. Stage
granularity matches the original's checkpoint granularity: ``charts``
checkpoints after every single country/genre HTTP call; ``search`` and
``browse`` checkpoint once per genre (after sweeping all terms/countries for
it), so one :meth:`fetch` call there does several HTTP requests, exactly as
the original's inner loops did between checkpoint saves.

Run it::

    python -m harvestkit podcastindex_podcasts [--output DIR] [--delay SECS]
                                                         [--sources charts,search,browse]
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from harvestkit.engine import PaginatedJSONSource, register, run_cli

# iTunes top-podcasts RSS feed (country + genre, no auth, max 200 per request).
CHARTS_COUNTRIES = [
    "us", "gb", "ca", "au", "de", "fr", "es", "it", "jp", "kr",
    "br", "mx", "in", "ru", "nl", "se", "no", "dk", "fi", "pl",
    "pt", "ar", "co", "cl", "za", "ng", "eg", "tr", "sa", "ae",
    "sg", "hk", "tw", "th", "id", "ph", "my", "nz", "ie", "at",
    "ch", "be", "cz", "hu", "ro", "ua", "gr", "il", "pk", "vn",
]
CHARTS_SIZE = 200  # max per iTunes RSS call

# Apple's podcast genres: itunes.apple.com/WebObjects/MZStoreServices.woa/ws/genres?id=26
ITUNES_GENRES: List[Tuple[int, str]] = [
    (26, "Podcasts"),
    (1301, "Arts"),
    (1482, "Books"),
    (1402, "Design"),
    (1459, "Fashion & Beauty"),
    (1306, "Food"),
    (1405, "Performing Arts"),
    (1406, "Visual Arts"),
    (1321, "Business"),
    (1410, "Careers"),
    (1493, "Entrepreneurship"),
    (1412, "Investing"),
    (1491, "Management"),
    (1492, "Marketing"),
    (1494, "Non-Profit"),
    (1303, "Comedy"),
    (1496, "Comedy Interviews"),
    (1495, "Improv"),
    (1497, "Stand-Up"),
    (1304, "Education"),
    (1501, "Courses"),
    (1499, "How To"),
    (1498, "Language Learning"),
    (1500, "Self-Improvement"),
    (1483, "Fiction"),
    (1486, "Comedy Fiction"),
    (1484, "Drama"),
    (1485, "Science Fiction"),
    (1511, "Government"),
    (1512, "Health & Fitness"),
    (1513, "Alternative Health"),
    (1514, "Fitness"),
    (1518, "Medicine"),
    (1517, "Mental Health"),
    (1515, "Nutrition"),
    (1516, "Sexuality"),
    (1487, "History"),
    (1305, "Kids & Family"),
    (1519, "Education for Kids"),
    (1521, "Parenting"),
    (1522, "Pets & Animals"),
    (1520, "Stories for Kids"),
    (1502, "Leisure"),
    (1510, "Animation & Manga"),
    (1503, "Automotive"),
    (1504, "Aviation"),
    (1506, "Crafts"),
    (1507, "Games"),
    (1505, "Hobbies"),
    (1508, "Home & Garden"),
    (1509, "Video Games"),
    (1310, "Music"),
    (1523, "Music Commentary"),
    (1524, "Music History"),
    (1525, "Music Interviews"),
    (1489, "News"),
    (1490, "Business News"),
    (1526, "Daily News"),
    (1531, "Entertainment News"),
    (1530, "News Commentary"),
    (1527, "Politics"),
    (1529, "Sports News"),
    (1528, "Tech News"),
    (1314, "Religion & Spirituality"),
    (1438, "Buddhism"),
    (1439, "Christianity"),
    (1463, "Hinduism"),
    (1440, "Islam"),
    (1441, "Judaism"),
    (1532, "Religion"),
    (1444, "Spirituality"),
    (1533, "Science"),
    (1538, "Astronomy"),
    (1539, "Chemistry"),
    (1540, "Earth Sciences"),
    (1541, "Life Sciences"),
    (1536, "Mathematics"),
    (1534, "Natural Sciences"),
    (1537, "Nature"),
    (1542, "Physics"),
    (1535, "Social Sciences"),
    (1324, "Society & Culture"),
    (1543, "Documentary"),
    (1302, "Personal Journals"),
    (1443, "Philosophy"),
    (1320, "Places & Travel"),
    (1544, "Relationships"),
    (1545, "Sports"),
    (1549, "Baseball"),
    (1548, "Basketball"),
    (1554, "Cricket"),
    (1560, "Fantasy Sports"),
    (1547, "Football"),
    (1553, "Golf"),
    (1550, "Hockey"),
    (1552, "Rugby"),
    (1551, "Running"),
    (1546, "Soccer"),
    (1558, "Swimming"),
    (1556, "Tennis"),
    (1557, "Volleyball"),
    (1559, "Wilderness"),
    (1555, "Wrestling"),
    (1309, "TV & Film"),
    (1562, "After Shows"),
    (1564, "Film History"),
    (1565, "Film Interviews"),
    (1563, "Film Reviews"),
    (1561, "TV Reviews"),
    (1318, "Technology"),
    (1488, "True Crime"),
]
_COMBOS: List[Tuple[int, str]] = [(0, "All")] + ITUNES_GENRES
_SEARCH_TERMS = ["", "a", "the", "podcast", "show", "talk", "radio", "daily", "weekly"]
_BROWSE_COUNTRIES = CHARTS_COUNTRIES[:30]


def map_chart_row(entry: Dict[str, Any], country: str, genre_name: str) -> Optional[Dict[str, Any]]:
    """Parse an iTunes RSS feed entry (im:name / im:artist / id[attributes])."""
    id_attrs = (entry.get("id") or {}).get("attributes") or {}
    iid = id_attrs.get("im:id")
    if not iid:
        return None
    name_obj = entry.get("im:name") or {}
    artist_obj = entry.get("im:artist") or {}
    img_list = entry.get("im:image") or []
    img = img_list[-1].get("label") if img_list else None
    link_obj = entry.get("link") or {}
    link_attrs = link_obj.get("attributes") or {}
    return {
        "itunes_id": iid,
        "title": name_obj.get("label") if isinstance(name_obj, dict) else str(name_obj),
        "author": artist_obj.get("label") if isinstance(artist_obj, dict) else None,
        "image": img,
        "genres": [genre_name] if genre_name else [],
        "url": link_attrs.get("href"),
        "description": None,
        "language": None,
        "episode_count": None,
        "explicit": None,
        "feed_url": None,
        "country_charts": [country],
        "source": "itunes_rss",
        "entity_type": "podcast",
    }


def map_search_row(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    iid = e.get("collectionId")
    if not iid:
        return None
    return {
        "itunes_id": str(iid),
        "title": e.get("collectionName"),
        "author": e.get("artistName"),
        "image": e.get("artworkUrl600") or e.get("artworkUrl100"),
        "genres": e.get("genres") or [],
        "url": e.get("collectionViewUrl"),
        "description": None,
        "language": None,
        "episode_count": e.get("trackCount"),
        "explicit": (e.get("contentAdvisoryRating") or "").lower() == "explicit",
        "feed_url": e.get("feedUrl"),
        "country_charts": [],
        "source": "itunes_search",
        "entity_type": "podcast",
    }


def map_browse_row(entry: Dict[str, Any], country: str, genre_name: str) -> Optional[Dict[str, Any]]:
    id_attrs = (entry.get("id") or {}).get("attributes") or {}
    iid = id_attrs.get("im:id")
    if not iid:
        return None
    title_obj = entry.get("im:name") or entry.get("title") or {}
    artist_obj = entry.get("im:artist") or {}
    genre_obj = (entry.get("category") or {}).get("attributes") or {}
    img_list = entry.get("im:image") or []
    img = img_list[-1].get("label") if img_list else None
    return {
        "itunes_id": iid,
        "title": title_obj.get("label") if isinstance(title_obj, dict) else str(title_obj),
        "author": artist_obj.get("label") if isinstance(artist_obj, dict) else None,
        "image": img,
        "genres": [genre_obj.get("term")] if genre_obj.get("term") else [genre_name],
        "url": None,
        "description": None,
        "language": None,
        "episode_count": None,
        "explicit": None,
        "feed_url": None,
        "country_charts": [country],
        "source": "apple_browse",
        "entity_type": "podcast",
    }


def _entries(data: Any) -> List[Dict[str, Any]]:
    """The entries of a top-podcasts feed. A feed of one entry gives an object."""
    feed = data.get("feed") if isinstance(data, dict) else None
    if not isinstance(feed, dict):
        raise RuntimeError("the reply is not a chart feed")
    entries = feed.get("entry") or []
    return [entries] if isinstance(entries, dict) else entries


def _map_all(records: List[Dict[str, Any]], mapper, *args) -> List[Dict[str, Any]]:
    rows = [row for row in (mapper(record, *args) for record in records) if row is not None]
    if records and not rows:
        raise RuntimeError("no record of the reply has an id")
    return rows


def _union(old: List[str], new: List[str]) -> List[str]:
    return list(dict.fromkeys([*old, *new]))


LOG = logging.getLogger(__name__)


@register
class PodcastIndexPodcastsSource(PaginatedJSONSource):
    name = "podcastindex_podcasts"
    id_field = "itunes_id"
    default_delay = 0.5

    user_agent = "iTunes/12.12 (Macintosh; OS X 12.0)"

    def __init__(self, *, delay: Optional[float] = None) -> None:
        super().__init__(delay=delay)
        self.sources: List[str] = ["charts", "search", "browse"]
        self._seen: set = set()

    @classmethod
    def add_cli_arguments(cls, parser) -> None:
        parser.add_argument("--sources", default="charts,search,browse",
                            help="Comma-separated: charts,search,browse (default: all)")

    def configure(self, args) -> None:
        sources = getattr(args, "sources", None)
        if sources:
            self.sources = [s.strip() for s in sources.split(",") if s.strip()]
            unknown = set(self.sources) - {"charts", "search", "browse"}
            if unknown or not self.sources:
                raise ValueError(f"--sources takes charts, search and browse, not {sources!r}")

    def initial_cursor(self) -> Dict[str, Any]:
        return self._start_of("charts")

    def _start_of(self, stage: str) -> Dict[str, Any]:
        order = ["charts", "search", "browse"]
        idx = order.index(stage)
        for candidate in order[idx:]:
            if candidate in self.sources:
                if candidate == "charts":
                    return {"stage": "charts", "cidx": 0, "gidx": 0, "table": 2}
                return {"stage": candidate, "gidx": 0, "table": 2}
        return {"stage": "done"}

    def _get(self, url: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """The JSON reply, or None for HTTP 400 or 404. Another failure raises
        after three tries."""
        for wait in (10, 30, None):
            self.throttle.wait()
            try:
                resp = self.session().get(url, params=params, timeout=30)
                if resp.status_code in (400, 404):
                    return None
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError):
                if wait is None:
                    raise
                time.sleep(wait)

    def _fetch_charts_step(self, cursor: Dict[str, Any]):
        cidx = int(cursor["cidx"])
        gidx = int(cursor["gidx"])
        country = CHARTS_COUNTRIES[cidx]
        gid, gname = _COMBOS[gidx]

        if gid == 0:
            url = f"https://itunes.apple.com/{country}/rss/toppodcasts/limit={CHARTS_SIZE}/explicit=true/json"
        else:
            url = f"https://itunes.apple.com/{country}/rss/toppodcasts/limit={CHARTS_SIZE}/genre={gid}/explicit=true/json"

        data = self._get(url)
        if data is None and gid == 0:
            raise RuntimeError(f"no top chart for {country!r}: {url}")
        rows = [] if data is None else _map_all(_entries(data), map_chart_row, country, gname)

        next_gidx = gidx + 1
        if next_gidx < len(_COMBOS):
            next_cursor = {"stage": "charts", "cidx": cidx, "gidx": next_gidx, "table": 2}
        else:
            next_cidx = cidx + 1
            if next_cidx < len(CHARTS_COUNTRIES):
                next_cursor = {"stage": "charts", "cidx": next_cidx, "gidx": 0, "table": 2}
            else:
                next_cursor = self._start_of("search")
        return rows, next_cursor

    def _fetch_search_step(self, cursor: Dict[str, Any]):
        gidx = int(cursor["gidx"])
        gid, gname = ITUNES_GENRES[gidx]

        rows = []
        for term in _SEARCH_TERMS:
            params = {"media": "podcast", "entity": "podcast", "genreId": gid, "limit": 200}
            if term:
                params["term"] = term
            data = self._get("https://itunes.apple.com/search", params)
            results = data.get("results") if isinstance(data, dict) else None
            if not isinstance(results, list):
                raise RuntimeError(f"no search results for genre {gid}")
            rows += _map_all(results, map_search_row)

        next_gidx = gidx + 1
        if next_gidx < len(ITUNES_GENRES):
            next_cursor = {"stage": "search", "gidx": next_gidx, "table": 2}
        else:
            next_cursor = self._start_of("browse")
        return rows, next_cursor

    def _fetch_browse_step(self, cursor: Dict[str, Any]):
        gidx = int(cursor["gidx"])
        gid, gname = ITUNES_GENRES[gidx]

        rows = []
        for country in _BROWSE_COUNTRIES:
            url = f"https://itunes.apple.com/{country}/rss/toppodcasts/limit=200/genre={gid}/explicit=true/json"
            data = self._get(url)
            if data is not None:
                rows += _map_all(_entries(data), map_browse_row, country, gname)

        next_gidx = gidx + 1
        if next_gidx < len(ITUNES_GENRES):
            next_cursor = {"stage": "browse", "gidx": next_gidx, "table": 2}
        else:
            next_cursor = None
        return rows, next_cursor

    def fetch(self, cursor: Dict[str, Any]):
        stage = cursor.get("stage", "done")
        if stage == "done":
            return [], None
        # an index into another genre table: start the stage again
        if cursor.get("table") != 2:
            cursor = self._start_of(stage)
        step = {"charts": self._fetch_charts_step, "search": self._fetch_search_step,
                "browse": self._fetch_browse_step}[cursor["stage"]]
        rows, next_cursor = step(cursor)
        self._note_repeats(rows)
        return rows, next_cursor

    def run(self, output_dir: Optional[Path] = None, *, limit: int = 0) -> int:
        try:
            return super().run(output_dir, limit=limit)
        finally:
            self._merge_repeats()

    def _repeats_path(self) -> Path:
        return self._output_dir / f"{self.name}_repeats.jsonl"

    def _note_repeats(self, rows: List[Dict[str, Any]]) -> None:
        """Save the countries and genres of the rows that the engine drops."""
        first: set = set()
        repeats = []
        for row in rows:
            if row["itunes_id"] in self._seen or row["itunes_id"] in first:
                repeats.append({k: row[k] for k in ("itunes_id", "country_charts", "genres")})
            first.add(row["itunes_id"])
        if repeats:
            self._drop_torn_line()
            with open(self._repeats_path(), "a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in repeats)

    def _drop_torn_line(self) -> None:
        """Remove the half line that a killed run left. The checkpoint did not
        move past its part, so the part is fetched again."""
        repeats = self._repeats_path()
        data = repeats.read_bytes() if repeats.exists() else b""
        if data and not data.endswith(b"\n"):
            LOG.warning("dropping the half-written last line of %s", repeats)
            os.truncate(repeats, data.rfind(b"\n") + 1)

    def _merge_repeats(self) -> None:
        """Add the saved countries and genres to the rows of the dataset."""
        repeats = self._repeats_path()
        if not repeats.exists():
            return
        self._drop_torn_line()
        more: Dict[str, List[Dict[str, Any]]] = {}
        # "\n" only: a text can hold U+2028 or U+0085
        for line in repeats.read_text(encoding="utf-8").split("\n")[:-1]:
            row = json.loads(line)
            more.setdefault(row["itunes_id"], []).append(row)
        dataset = self._output_dir / f"{self.name}.jsonl"
        merged = dataset.with_suffix(".merged")
        with open(dataset, encoding="utf-8") as src, open(merged, "w", encoding="utf-8") as out:
            for line in src:
                row = json.loads(line)
                for repeat in more.get(row["itunes_id"], []):
                    for key in ("country_charts", "genres"):
                        row[key] = _union(row[key], repeat[key])
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
        merged.replace(dataset)
        repeats.unlink()


if __name__ == "__main__":
    raise SystemExit(run_cli(PodcastIndexPodcastsSource))
