from __future__ import annotations

from datetime import UTC, datetime

from corechristianity_sync import cli
from corechristianity_sync.config import AppConfig, ReadeckConfig, SiteConfig, SourceConfig
from corechristianity_sync.models import Article, ResourceType


def test_live_test_cleanup_deletes_only_created_bookmarks(monkeypatch) -> None:
    deleted: list[str] = []

    class FakeReadeckClient:
        def __init__(self, config: ReadeckConfig) -> None:
            self.config = config

        def push_article(self, article: Article, html: str) -> str:
            return f"created-{article.slug}"

        def get_bookmark(self, bookmark_id: str) -> dict[str, object]:
            return {"loaded": True}

        def download_bookmark_file(self, bookmark_id: str, name: str) -> bytes:
            if name == "article.md":
                return b"Original markdown"
            return make_epub()

        def delete_bookmark(self, bookmark_id: str) -> None:
            deleted.append(bookmark_id)

    article = make_article()
    monkeypatch.setattr(cli, "fetch_articles", lambda config: [article])
    monkeypatch.setattr(
        cli,
        "maybe_translate_articles",
        lambda articles, config, cache_dir, bible_config=None: None,
    )
    monkeypatch.setattr(
        cli,
        "write_static_site",
        lambda articles, config: {article.slug: "<p>x</p>"},
    )
    monkeypatch.setattr(cli, "ReadeckClient", FakeReadeckClient)

    cli.run_live_test(
        AppConfig(readeck=ReadeckConfig(enabled=True, base_url="https://r", token="t")),
        limit=1,
        debug_label="cc-debug",
        cleanup=True,
        wait_seconds=1,
    )

    assert deleted == ["created-articles/title"]


def test_fetch_articles_merges_latest_incremental_and_state_articles(
    monkeypatch,
    tmp_path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        """
{
  "latest": [
    {
      "slug": "articles/old",
      "url": "https://corechristianity.com/resources/articles/old",
      "title": "Old",
      "translated_title": "Old",
      "published": "2026-05-20T00:00:00+00:00"
    }
  ]
}
""".strip(),
        encoding="utf-8",
    )
    latest = make_article("articles/latest", datetime(2026, 5, 27, tzinfo=UTC))
    incremental = make_article("articles/new", datetime(2026, 5, 26, tzinfo=UTC))
    old = make_article("articles/old", datetime(2026, 5, 20, tzinfo=UTC))

    class FakeSanityClient:
        def __init__(self, source: SourceConfig) -> None:
            self.source = source

        def fetch_latest(self) -> list[Article]:
            return [latest]

        def fetch_since(self, since: datetime) -> list[Article]:
            assert since == datetime(2026, 5, 20, tzinfo=UTC)
            return [incremental]

        def fetch_by_slug(self, slug: str) -> Article | None:
            assert slug == "articles/old"
            return old

    monkeypatch.setattr(cli, "SanityClient", FakeSanityClient)

    articles = cli.fetch_articles(
        AppConfig(
            site=SiteConfig(state_file=state_file),
            source=SourceConfig(include_state_articles=True),
        )
    )

    assert [article.slug for article in articles] == [
        "articles/latest",
        "articles/new",
        "articles/old",
    ]


def test_fetch_articles_defaults_to_latest_window_only(monkeypatch) -> None:
    latest = make_article("articles/latest", datetime(2026, 5, 27, tzinfo=UTC))

    class FakeSanityClient:
        def __init__(self, source: SourceConfig) -> None:
            self.source = source

        def fetch_latest(self) -> list[Article]:
            return [latest]

        def fetch_since(self, since: datetime) -> list[Article]:
            raise AssertionError("stateless latest-window mode should not fetch since state")

        def fetch_by_slug(self, slug: str) -> Article | None:
            raise AssertionError("stateless latest-window mode should not refresh state slugs")

    monkeypatch.setattr(cli, "SanityClient", FakeSanityClient)

    articles = cli.fetch_articles(AppConfig())

    assert [article.slug for article in articles] == ["articles/latest"]


def make_article(
    slug: str = "articles/title",
    publish_date: datetime | None = None,
) -> Article:
    return Article(
        title="Title",
        slug=slug,
        url=f"https://corechristianity.com/resources/{slug}",
        publish_date=publish_date or datetime(2026, 5, 26, tzinfo=UTC),
        resource_type=ResourceType(name="Articles", slug="articles"),
        authors=[],
        excerpt=[],
        content=[],
        translated_title="标题",
    )


def make_epub() -> bytes:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("OEBPS/content.xhtml", "<html>Original markdown</html>" + ("x" * 1200))
        archive.writestr("OEBPS/image.png", b"png")
    return buffer.getvalue()
