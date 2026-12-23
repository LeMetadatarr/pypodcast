# pypodcast
<!-- agent-hint
covers: what the package does, install, one example, links
source: pypodcast/harvest/__init__.py, pypodcast/harvest/listennotes_podcasts.py, pyproject.toml
generated: no
verify: python ../.github/scripts/check_examples.py
see: docs/index.md
-->

pypodcast collects podcast shows into JSONL files, from ListenNotes and from the Apple podcast directory. It needs no key.

## Install

Python 3.11 or later. The package is not on PyPI.

```bash
git clone https://github.com/LeMetadatarr/pypodcast
cd pypodcast
uv venv
source .venv/bin/activate
uv pip install --prerelease=allow .
```

The extra `hf` installs the Hugging Face publisher. The extra `stealth` installs `unblock_requests`, which the ListenNotes harvest then uses: `uv pip install --prerelease=allow ".[hf,stealth]"`.

## Example

This example sends nothing to ListenNotes. A source of its own answers with made-up pages: one listing and one show.

```python
import json
from pathlib import Path

import requests
from pypodcast.harvest.listennotes_podcasts import ListenNotesPodcastsSource

SHOW = "https://www.listennotes.com/podcasts/made-up-show-abcdefghij12/"


def script(data):
    return '<script type="application/ld+json">' + json.dumps(data) + "</script>"


class MadeUpSite:
    def get(self, url, **kwargs):
        if url == SHOW:
            text = script({"@type": "PodcastSeries", "name": "Made Up Show"})
        else:
            text = script({"@type": "ItemList", "itemListElement": [{"url": SHOW}]})
        reply = requests.Response()
        reply.status_code, reply.url, reply.encoding = 200, url, "utf-8"
        reply._content = text.encode()
        return reply


class MadeUpShows(ListenNotesPodcastsSource):
    def session(self):
        return MadeUpSite()


source = MadeUpShows(delay=0)
source.do_search = False
print(source.run(Path("out")))
row = json.loads(Path("out/listennotes_podcasts.jsonl").read_text())
print(row["ln_id"], row["title"])
```

```text
1
abcdefghij12 Made Up Show
```

## Documentation

| Page | Content |
| :--- | :--- |
| [Index](docs/index.md) | The reading order |
| [ListenNotes](docs/listennotes.md) | The listing and the keyword search |
| [Apple](docs/apple.md) | Charts, search and genre lists |
| [Dataset](docs/dataset.md) | The fields of the rows |

## Terms

You are responsible for the terms of ListenNotes and of Apple.

## Licence

Apache-2.0.
