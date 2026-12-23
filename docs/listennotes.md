# ListenNotes
<!-- agent-hint
covers: listennotes_podcasts: stages, options, errors, resume
source: pypodcast/harvest/listennotes_podcasts.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: apple.md
-->

```bash
pypodcast-harvest listennotes_podcasts --output datasets
pypodcast-harvest listennotes_podcasts --output datasets --no-search
```

The source reads the list of `/best-podcasts/` page by page. Then it searches a fixed list of keywords, at most 19 result pages for each one. It requests the page of each show that it does not have. `--no-search` leaves the keywords out. A complete harvest with `--no-search` does not do the search later.

A request follows the last one after 2.5 seconds. Without `--output`, the files go to `~/.cache/metadatarr/scrapers`. The harvestkit options such as `--delay`, `--limit` and `--refresh` work, see the [harvestkit documentation](https://github.com/LeMetadatarr/harvestkit/tree/dev/docs).

`--refresh` collects all again and replaces the dataset. When rows of the old file are not in the new one, the old file stays as `listennotes_podcasts.jsonl.kept-1`, or the next free number, with a warning. A show can be missing because ListenNotes gave a short or general page.

## Errors

| Answer | Effect |
| :--- | :--- |
| 429 | Waits the `Retry-After` time, 60 seconds without one, and tries one more time |
| 400, 404 or 410 for a show | The show is skipped |
| 400, 404 or 410 for a later list page | The end of that list |
| Another error status, a first page of the list without shows, a show page without a title | The run stops with the error |

The run also stops when the list repeats an earlier page or has more than 200 pages. The next run continues from the saved page.

---
[← Prev](index.md) · [Home](index.md) · [Next →](apple.md)
