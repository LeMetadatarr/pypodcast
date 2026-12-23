"""A failed site raises and resumes; no row or chart is lost."""
import json
import pathlib
import time

import pytest
import requests

from pypodcast.harvest import listennotes_podcasts
from pypodcast.harvest.listennotes_podcasts import ListenNotesPodcastsSource
from pypodcast.harvest.podcastindex_podcasts import ITUNES_GENRES, PodcastIndexPodcastsSource

APPLE = json.loads((pathlib.Path(__file__).parent / "fixtures" / "apple_genres.json").read_text())


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda seconds: None)


def reply(body, status=200):
    resp = requests.Response()
    resp.status_code, resp.encoding = status, "utf-8"
    resp._content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
    return resp


class Site:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def get(self, url, params=None, timeout=None):
        assert timeout
        self.asked.append(url)
        result = self.answer(url)
        if isinstance(result, Exception):
            raise result
        return reply(*result) if isinstance(result, tuple) else reply(result)


def source(cls, answer, **options):
    src = cls(delay=0)
    src._session = Site(answer)
    for name, value in options.items():
        setattr(src, name, value)
    return src


def rows(folder, name):
    path = folder / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def jsonld(data):
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def links(*ids):
    return jsonld({"@type": "ItemList", "itemListElement": [
        {"url": f"https://www.listennotes.com/podcasts/show-{i:012d}/"} for i in ids]})


def listen_site(url):
    if "/podcasts/show-" in url:
        return jsonld({"@type": "PodcastSeries", "name": url})
    page = int(url.split("page=")[1]) if "page=" in url else 1
    return links(*range(page * 10, page * 10 + (10 if page < 3 else 9))) if page <= 3 else ("", 404)


def test_every_page_of_the_listing_is_written(tmp_path):
    source(ListenNotesPodcastsSource, listen_site, do_search=False).run(tmp_path)
    assert len(rows(tmp_path, "listennotes_podcasts")) == 29


FAILURES = {"network": requests.ConnectionError("down"), "403": ("", 403), "500": ("", 500),
            "challenge": "<html>Just a moment...</html>"}


@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES)
@pytest.mark.parametrize("cls", [ListenNotesPodcastsSource, PodcastIndexPodcastsSource])
def test_a_failed_site_is_not_a_complete_harvest(tmp_path, cls, failure):
    for _ in range(2):
        src = source(cls, lambda url: failure)
        with pytest.raises((RuntimeError, requests.RequestException, ValueError)):
            src.run(tmp_path)
        assert src._session.asked


def test_a_failed_show_page_is_asked_again(tmp_path):
    broken = [True]

    def site(url):
        if url.endswith("show-000000000021/") and broken:
            return ("", 500)
        return listen_site(url)

    with pytest.raises(requests.HTTPError):
        source(ListenNotesPodcastsSource, site, do_search=False).run(tmp_path)
    assert len(rows(tmp_path, "listennotes_podcasts")) == 10
    broken.clear()
    source(ListenNotesPodcastsSource, site, do_search=False).run(tmp_path)
    assert len(rows(tmp_path, "listennotes_podcasts")) == 29


@pytest.mark.parametrize("stage", ["search", "browse"])
def test_a_reply_of_another_shape_raises(tmp_path, stage):
    with pytest.raises(RuntimeError):
        source(PodcastIndexPodcastsSource, lambda url: {"error": "x"}, sources=[stage]).run(tmp_path)


def test_an_unknown_source_name_is_refused():
    args = type("Args", (), {"sources": "chart"})
    with pytest.raises(ValueError):
        PodcastIndexPodcastsSource().configure(args)


def chart(*ids):
    entries = [{"id": {"attributes": {"im:id": str(i)}}} for i in ids]
    return {"feed": {"entry": entries[0] if len(entries) == 1 else entries}}


def test_a_feed_of_one_entry_gives_one_row(tmp_path):
    source(PodcastIndexPodcastsSource, lambda url: chart(2), sources=["charts"]).run(tmp_path, limit=1)
    assert [r["itunes_id"] for r in rows(tmp_path, "podcastindex_podcasts")] == ["2"]


def test_a_show_lists_all_its_countries_and_genres(tmp_path):
    def site(url):
        return chart(2) if "/us/" in url or "/gb/" in url else requests.ConnectionError("stop")

    with pytest.raises(requests.ConnectionError):
        source(PodcastIndexPodcastsSource, site, sources=["charts"]).run(tmp_path)
    [row] = rows(tmp_path, "podcastindex_podcasts")
    assert row["country_charts"] == ["us", "gb"]
    assert row["genres"] == ["All", *[name for _, name in ITUNES_GENRES]]


def test_the_genre_table_is_the_one_of_apple():
    assert len(ITUNES_GENRES) == len(dict(ITUNES_GENRES)) == 111
    assert {str(i): name for i, name in ITUNES_GENRES} == APPLE


def test_a_checkpoint_of_the_old_genre_table_starts_its_stage_again():
    src = source(PodcastIndexPodcastsSource, lambda url: chart(2), sources=["charts"])
    src._output_dir = None
    _, cursor = src.fetch({"stage": "charts", "cidx": 7, "gidx": 40})
    assert (cursor["cidx"], cursor["gidx"]) == (0, 1)


@pytest.mark.parametrize("step, message", [(0, "earlier page again"), (10, "more than 5 pages")],
                         ids=["repeats", "never ends"])
def test_a_listing_that_does_not_end_raises(tmp_path, monkeypatch, step, message):
    monkeypatch.setattr(listennotes_podcasts, "_MAX_LISTING_PAGES", 5, raising=False)

    def site(url):
        if "/podcasts/show-" in url:
            return listen_site(url)
        page = int(url.split("page=")[1]) if "page=" in url else 1
        return links(*range(page * step, page * step + 10)) if page <= 8 else ("", 404)

    with pytest.raises(RuntimeError, match=message):
        source(ListenNotesPodcastsSource, site, do_search=False).run(tmp_path)


def feed(url):
    return chart(2) if "/us/" in url or "/gb/" in url else requests.ConnectionError("stop")


def test_a_half_written_last_repeat_is_dropped(tmp_path, caplog):
    (tmp_path / "podcastindex_podcasts_repeats.jsonl").write_text('{"itunes_id": "2", "country_')
    with pytest.raises(requests.ConnectionError):
        source(PodcastIndexPodcastsSource, feed, sources=["charts"]).run(tmp_path)
    [row] = rows(tmp_path, "podcastindex_podcasts")
    assert row["country_charts"] == ["us", "gb"]
    assert "half-written" in caplog.text
    assert not (tmp_path / "podcastindex_podcasts_repeats.jsonl").exists()


def test_a_bad_line_elsewhere_raises(tmp_path):
    (tmp_path / "podcastindex_podcasts_repeats.jsonl").write_text(
        'broken\n{"itunes_id": "2", "country_charts": [], "genres": []}\n')
    with pytest.raises(json.JSONDecodeError):
        source(PodcastIndexPodcastsSource, feed, sources=["charts"]).run(tmp_path)


def test_a_half_written_row_of_the_dataset_does_not_stop_the_merge(tmp_path):
    (tmp_path / "podcastindex_podcasts.jsonl").write_text('{"itunes_id": "9", "tit')
    with pytest.raises(requests.ConnectionError):
        source(PodcastIndexPodcastsSource, feed, sources=["charts"]).run(tmp_path)
    [row] = rows(tmp_path, "podcastindex_podcasts")  # the engine cuts the half row
    assert row["country_charts"] == ["us", "gb"]


@pytest.mark.parametrize("separator", ["\u2028", "\u0085"], ids=["U+2028", "U+0085"])
def test_a_line_separator_inside_a_text_is_kept(tmp_path, separator):
    row = {"itunes_id": "2", "country_charts": ["us"], "genres": []}
    repeat = {"itunes_id": "2", "country_charts": ["gb"], "genres": [f"a{separator}b"]}
    for name, record in (("", row), ("_repeats", repeat)):
        (tmp_path / f"podcastindex_podcasts{name}.jsonl").write_text(
            json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    src = source(PodcastIndexPodcastsSource, feed)
    src._output_dir = tmp_path
    src._merge_repeats()
    merged = json.loads((tmp_path / "podcastindex_podcasts.jsonl").read_text(encoding="utf-8"))
    assert merged["genres"] == [f"a{separator}b"]
    assert merged["country_charts"] == ["us", "gb"]


@pytest.mark.parametrize("header, seconds", [
    ("7", 7), (None, 60), ("soon", 60), ("Wed, 21 Oct 2015 07:28:00 GMT", 0),
    ("Thu, 01 Jan 1970 00:10:00 GMT", 100),
])
def test_a_429_waits_for_seconds_or_a_date(header, seconds, monkeypatch):
    waits, replies = [], [reply("", 429), reply("<html></html>")]
    if header is not None:
        replies[0].headers["Retry-After"] = header
    monkeypatch.setattr(time, "time", lambda: 500.0)
    monkeypatch.setattr(time, "sleep", waits.append)
    source = ListenNotesPodcastsSource(delay=0)
    source._session = type("S", (), {"get": lambda self, url, timeout=None: replies.pop(0)})()
    assert source._get("https://www.listennotes.com/x").status_code == 200
    assert seconds in waits
