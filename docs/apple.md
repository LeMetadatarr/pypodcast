# Apple
<!-- agent-hint
covers: podcastindex_podcasts: charts, search, browse, repeats, errors
source: pypodcast/harvest/podcastindex_podcasts.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: dataset.md
-->

The source `podcastindex_podcasts` reads Apple and iTunes addresses. It does not use the PodcastIndex service.

```bash
pypodcast-harvest podcastindex_podcasts --output datasets --sources charts,search,browse
```

| Part | What it reads |
| :--- | :--- |
| `charts` | Top podcasts of 50 countries, for all and for each genre |
| `search` | The iTunes search, for each genre and nine terms |
| `browse` | Top lists of each genre in 30 countries |

`--sources` selects parts. Another name stops the run. A request follows the last one after 0.5 seconds. Without `--output`, the files go to `~/.cache/metadatarr/scrapers`.

A show that more than one list holds has one row. The countries and genres of the other lists are kept in `podcastindex_podcasts_repeats.jsonl` and added to the row when the run ends, also after an error.

## Errors and resume

A request is tried three times, with waits of 10 and 30 seconds. An answer 400 or 404 counts as an empty list, but the chart of all genres of a country must exist. A reply that is not a chart or has no results stops the run. The next run continues from the saved step.

`--refresh` of harvestkit does not work for this source: the run ends with a message, and the files do not change. To collect all again, use another output folder.

---
[← Prev](listennotes.md) · [Home](index.md) · [Next →](dataset.md)
