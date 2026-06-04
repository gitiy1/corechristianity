import json
from datetime import UTC, datetime

import httpx

from corechristianity_sync.config import SourceConfig
from corechristianity_sync.sanity import SanityClient, parse_article


def test_fetch_latest_uses_sanity_query_with_type_filter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        assert "_type" in params["query"]
        assert "!resource_type->noIndex" in params["query"]
        assert json.loads(params["$types"]) == ["articles"]
        assert json.loads(params["$limit"]) == 0
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "title": "Title",
                        "slug": "articles/title",
                        "publish_date": "2026-05-26T15:00:00.000Z",
                        "resource_type": {"name": "Articles", "slug": "articles"},
                        "author": [
                            {
                                "title": "Ronnie Brown",
                                "slug": "ronnie-brown",
                                "author_bio": "Bio",
                                "author_image": {
                                    "asset": {"url": "https://example.test/ronnie.png"}
                                },
                            }
                        ],
                        "primary_topic": {"title": "Baptism", "slug": "baptism"},
                        "secondary_topics": [{"title": "The Covenants", "slug": "the-covenants"}],
                        "excerpt": [],
                        "resource_content": [],
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sanity = SanityClient(SourceConfig(limit=1, resource_types=["articles"]), client=client)

    articles = sanity.fetch_latest()

    assert articles[0].url == "https://corechristianity.com/resources/articles/title"
    assert articles[0].authors[0].bio == "Bio"
    assert articles[0].authors[0].image_url == "https://example.test/ronnie.png"
    assert [topic.title for topic in articles[0].topics] == ["Baptism", "The Covenants"]


def test_parse_article_allows_primary_topic_without_secondary_topics() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "title": "Title",
                        "slug": "articles/title",
                        "publish_date": "2026-05-26T15:00:00.000Z",
                        "resource_type": {"name": "Articles", "slug": "articles"},
                        "author": [],
                        "primary_topic": {"title": "Grace", "slug": "grace"},
                        "secondary_topics": None,
                        "excerpt": [],
                        "resource_content": [],
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sanity = SanityClient(SourceConfig(limit=1), client=client)

    articles = sanity.fetch_latest()

    assert [topic.title for topic in articles[0].topics] == ["Grace"]


def test_fetch_since_uses_publish_date_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        assert "publish_date > $since" in params["query"]
        assert "!resource_type->noIndex" in params["query"]
        assert json.loads(params["$since"]) == "2026-05-20T00:00:00+00:00"
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "title": "New",
                        "slug": "articles/new",
                        "publish_date": "2026-05-21T00:00:00.000Z",
                        "resource_type": {"name": "Articles", "slug": "articles"},
                        "author": [],
                        "excerpt": [],
                        "resource_content": [],
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sanity = SanityClient(SourceConfig(limit=1), client=client)

    articles = sanity.fetch_since(datetime(2026, 5, 20, tzinfo=UTC))

    assert [article.slug for article in articles] == ["articles/new"]


def test_parse_guide_expands_intro_download_and_inserted_resources() -> None:
    article = parse_article(
        {
            "title": "Guide",
            "slug": "guides/guide",
            "publish_date": "2026-05-21T00:00:00.000Z",
            "resource_type": {"name": "Guides", "slug": "guides"},
            "author": [],
            "excerpt": [
                {
                    "_type": "block",
                    "children": [{"text": ".", "marks": []}],
                    "markDefs": [],
                }
            ],
            "intro_content": [
                {
                    "_type": "block",
                    "style": "normal",
                    "children": [{"text": "\n", "marks": []}],
                    "markDefs": [],
                },
                {
                    "_type": "block",
                    "style": "normal",
                    "children": [{"text": "Intro", "marks": []}],
                    "markDefs": [],
                }
            ],
            "download": {
                "url": "https://cdn.sanity.io/files/3y7lyjyz/production/guide.pdf",
                "originalFilename": "guide.pdf",
            },
            "guide_body": [
                {"_type": "numbered_title", "title": "One"},
                {
                    "_type": "insert_resource",
                    "resource": {
                        "resource_content": [
                            {
                                "_type": "block",
                                "children": [{"text": "   ", "marks": []}],
                                "markDefs": [],
                            },
                            {
                                "_type": "fancy_blockquote",
                                "quotation": "Verse text",
                                "citation": "Hebrews 11:3",
                            },
                            {
                                "_type": "block",
                                "children": [{"text": "Body", "marks": []}],
                                "markDefs": [],
                            },
                        ]
                    },
                },
            ],
        }
    )

    assert [block["_type"] for block in article.content] == [
        "block",
        "block",
        "horizontal_rule",
        "block",
        "fancy_blockquote",
        "block",
    ]
    assert article.content[1]["children"][1]["text"] == "guide.pdf"
    assert article.content[3]["style"] == "h2"
    assert article.content[4]["citation"] == "Hebrews 11:3"
    assert article.excerpt[0]["children"][0]["text"] == "Intro"
