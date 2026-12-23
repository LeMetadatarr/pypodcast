# Dataset
<!-- agent-hint
covers: fields of the two row types, publishing
source: pypodcast/harvest/listennotes_podcasts.py, pypodcast/harvest/podcastindex_podcasts.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: apple.md
-->

Each source writes one JSON object on each line, in `{source}.jsonl`. A field that the source does not give is null or an empty list.

## `listennotes_podcasts`

| Field | Type | Content |
| :--- | :--- | :--- |
| `ln_id` | string | ListenNotes id |
| `ln_url` | string | Page of the show |
| `title` | string | Title |
| `author`, `language`, `website`, `image` | string or null | From the page |
| `description` | string or null | At most 600 characters |
| `genres` | list of strings | Genres of the page data |
| `episode_count`, `listen_score` | integer or null | When the page shows them |
| `global_rank` | string or null | When the page shows it |
| `entity_type` | string | `podcast` |

## `podcastindex_podcasts`

| Field | Type | Content |
| :--- | :--- | :--- |
| `itunes_id` | string | iTunes id |
| `title`, `author`, `image`, `url` | string or null | Show and its address. Rows of `browse` have no `url` |
| `genres` | list of strings | Genre names, and `All` for a show of the chart of all genres |
| `country_charts` | list of strings | Countries whose lists hold the show |
| `source` | string | `itunes_rss`, `itunes_search` or `apple_browse` |
| `episode_count`, `explicit`, `feed_url` | integer, boolean, string, or null | Only for `itunes_search` rows |
| `description`, `language` | null | No list gives them |
| `entity_type` | string | `podcast` |

The fields of a row come from the first list that had the show. Later lists add only countries and genres.

## Publish

`python -m harvestkit.publish --name listennotes_podcasts --output datasets --license ID` publishes a file. It needs the extra `hf`, and you choose the licence.

---
[← Prev](apple.md) · [Home](index.md)
