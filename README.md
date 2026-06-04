# Core Christianity Sync

Generate KOReader-friendly bilingual HTML and RSS feeds for Core Christianity, then optionally
push the rendered articles to a self-hosted Readeck instance.

The project keeps secrets out of the repository. Configure API keys, Readeck endpoint, and public
Pages URL with environment variables, `.env`, or a private config file.

## Quick Start

```bash
uv sync
uv run cc-sync --config config.example.yml run
```

The default pipeline:

1. Fetches recent published Core Christianity resources from the public Sanity API.
2. Renders Sanity Portable Text to clean e-reader HTML.
3. Optionally translates title and body with an OpenAI-compatible API.
4. Writes static HTML plus `feed.xml` and `feed.zh.xml`.
5. Optionally pushes bilingual HTML to Readeck and prunes older synced bookmarks.

By default each run is a fixed latest-window sync: `source.limit` controls how many items are
present in RSS/Pages, stale article HTML files are removed from `public/articles/`, and Readeck
keeps `readeck.keep` owned bookmarks after pushing the current window. Set
`source.include_state_articles: true` only if you want to refresh and preserve slugs already
recorded in `.cc-sync/state.json`.

The default sync includes text-first resource types:

- `articles`
- `top-questions`
- `core-truths`
- `guides`

Guides are expanded into continuous e-reader text: introductions are preserved, collection
entries become section headings, and embedded resources are unfolded inline. `episodes` and
`videos` are left out so generated feeds do not include audio players, YouTube embeds, or other
media-first UI.

## Environment

For local debugging, copy `.env.example` to `.env`. The CLI loads `.env` by default before
expanding `${ENV_VAR}` placeholders in YAML, while already exported shell variables win over file
values. YAML remains the structured configuration; `.env` is only for local secrets and quick
switches.

```bash
export OPENAI_API_KEY="..."
# Optional: comma-separated or newline-separated keys; requests rotate through them.
export OPENAI_API_KEYS="key-a,key-b"
export OPENAI_BASE_URL="https://openai-compatible.example/v1"
export READECK_BASE_URL="https://readeck.example.org"
export READECK_TOKEN="..."
export SITE_BASE_URL="https://user.github.io/repo"
export TRANSLATION_ENABLED="true"
export READECK_ENABLED="false"
```

## Commands

```bash
uv run cc-sync --config config.example.yml fetch
uv run cc-sync --config config.example.yml build
uv run cc-sync --config config.example.yml push-readeck
uv run cc-sync --config config.example.yml run
uv run cc-sync --config config.example.yml live-test --limit 3 --debug-label cc-debug --cleanup
```

Use `--env-file path/to/file` if you want a separate debug environment file.

## Translation

Translation is OpenAI-compatible and tuned for Core Christianity articles: it preserves HTML,
scripture references, names, dates, URLs, and citation markers, while translating visible prose
into faithful e-reader friendly Chinese. Direct Bible quotations can use an OpenAI-compatible
`lookup_bible` tool backed by the eBible Chinese Union Version with New Punctuation, Shen Edition
USFX archive, so the model can query exact Scripture wording instead of paraphrasing from memory.

The default bilingual layout is `parallel`: each rendered block is shown as English original first,
then Chinese translation. This works well in KOReader because each paragraph stays local and
readable. Set `bilingual_mode: "translation_first"` to place the full Chinese translation first,
then the full English original in a trailing `Original` section.

Useful knobs in `translation`:

- `api_key` is enough for one key; `api_keys` can hold a comma-separated, newline-separated, or
  YAML list of keys, and translation requests rotate through them.
- `request_interval_seconds` and `rpm` throttle free or rate-limited APIs.
- `chunk_chars`, `batch_enabled`, `max_batch_items`, and `max_batch_chars` control request size.
- `max_retries` and `base_retry_delay_seconds` retry timeouts, network failures, 408, 409, 429,
  and 5xx responses.
- `max_requests_per_run: 0` means no request budget cap.
- `budget_exceeded: "keep_original"` leaves remaining articles untranslated after the request
  budget is reached.

Useful knobs in `bible`:

- `enabled` controls whether translation requests expose the `lookup_bible` tool.
- `usfx_zip_path` points to `cmn-cu89s_usfx.zip`. The GitHub Action downloads it into
  `.cc-sync/cache/` before translation; local runs can use the same path.

## GitHub Actions

Copy `.github/workflows/sync.yml` and set these repository secrets or variables:

- `OPENAI_API_KEY`
- `OPENAI_API_KEYS` if you want key rotation instead of a single key
- `READECK_TOKEN` if Readeck push is enabled
- `READECK_BASE_URL`
- `SITE_BASE_URL`

Use repository variables for non-secret values when possible.
