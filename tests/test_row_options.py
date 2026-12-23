"""A refresh of other options keeps the old file; of the same options, none."""
import json

import pytest
from harvestkit import run_cli

from pypodcast.harvest.listennotes_podcasts import ListenNotesPodcastsSource
from pypodcast.harvest.podcastindex_podcasts import PodcastIndexPodcastsSource

SOURCES = [
    (ListenNotesPodcastsSource, (), ("--no-search",)),
    (PodcastIndexPodcastsSource, ("--sources", "charts"), ("--sources", "search")),
]


def harvest(monkeypatch, source, folder, *args, ids=("1", "2", "3")):
    monkeypatch.setattr(source, "fetch",
                        lambda self, cursor: ([{source.id_field: n} for n in ids], None))
    run_cli(source, ["--output", str(folder), "--delay", "0", *args])


def rows(folder, source, suffix=""):
    path = folder / f"{source.dataset_name or source.name}.jsonl{suffix}"
    return [json.loads(line)[source.id_field] for line in path.read_text().splitlines()]


@pytest.mark.parametrize("source, options, other", SOURCES)
def test_the_same_options_drop_a_removed_row_and_keep_no_file(
        tmp_path, monkeypatch, source, options, other):
    harvest(monkeypatch, source, tmp_path, *options)
    harvest(monkeypatch, source, tmp_path, *options, "--refresh", ids=("1", "3"))

    assert rows(tmp_path, source) == ["1", "3"]
    assert not list(tmp_path.glob("*.kept-*"))


@pytest.mark.parametrize("source, options, other", SOURCES)
def test_other_options_keep_the_old_file(tmp_path, monkeypatch, source, options, other):
    harvest(monkeypatch, source, tmp_path, *options)
    harvest(monkeypatch, source, tmp_path, *other, "--refresh", ids=("1",))

    assert rows(tmp_path, source, ".kept-1") == ["1", "2", "3"]
