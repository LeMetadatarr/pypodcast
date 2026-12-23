# AGENTS.md

pypodcast harvests podcast shows from ListenNotes and the Apple directory.

| Path | Content |
| :--- | :--- |
| `pypodcast/harvest/listennotes_podcasts.py` | ListenNotes pages |
| `pypodcast/harvest/podcastindex_podcasts.py` | Apple and iTunes lists |
| `tests/` | Tests |

Setup and tests:

```bash
uv venv
uv pip install --prerelease=allow -e ".[test]"
.venv/bin/pytest -m "not live"
```

Rules:

- A failed request never counts as the end of a list.
- Tests and examples use made-up pages.
- Never edit `pypodcast/version.py`.
