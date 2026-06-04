from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx
from dateutil.parser import isoparse

from corechristianity_sync.config import SourceConfig
from corechristianity_sync.models import Article, Author, ResourceType, Topic

RESOURCE_FIELDS = """
title,
"slug": slug.current,
publish_date,
excerpt,
resource_content[]{
  ...,
  markDefs[]{..., note[]{..., markDefs[]{...}}}
},
intro_content[]{
  ...,
  markDefs[]{..., note[]{..., markDefs[]{...}}}
},
guide_body[]{
  ...,
  resource->{
    title,
    "slug": slug.current,
    excerpt,
    "resource_type": resource_type->{name, "slug": slug.current},
    resource_content[]{
      ...,
      markDefs[]{..., note[]{..., markDefs[]{...}}}
    }
  }
},
"download": downloadable_file.asset->{url, originalFilename},
"resource_type": resource_type->{name, "slug": slug.current},
"author": author[]->{
  title,
  "slug": slug.current,
  author_bio,
  author_image{asset->{url}, alt},
  image{asset->{url}, alt},
  headshot{asset->{url}, alt}
},
"primary_topic": primary_topic->{title, name, "slug": slug.current},
"secondary_topics": secondary_topics[]->{title, name, "slug": slug.current},
"image": promo_image.asset->url,
promo_image_alt,
promo_image_credit
"""


class SanityClient:
    def __init__(self, config: SourceConfig, client: httpx.Client | None = None) -> None:
        self.config = config
        self.client = client or httpx.Client(timeout=30)

    @property
    def endpoint(self) -> str:
        return (
            f"https://{self.config.sanity_project_id}.api.sanity.io/"
            f"v{self.config.sanity_api_version}/data/query/{self.config.sanity_dataset}"
        )

    def fetch_latest(self) -> list[Article]:
        type_filter = ""
        params: dict[str, Any] = {"limit": self.config.limit - 1}
        if self.config.resource_types:
            type_filter = " && resource_type->slug.current in $types"
            params["types"] = self.config.resource_types

        query = (
            f'*[_type == "resource" && title != null && publish_date < now() '
            f"&& !resource_type->noIndex{type_filter}] "
            f"| order(publish_date desc) [0..$limit] {{{RESOURCE_FIELDS}}}"
        )
        result = self._query(query, params)
        return [parse_article(item) for item in result]

    def fetch_since(self, since: datetime) -> list[Article]:
        type_filter = ""
        params: dict[str, Any] = {"since": since.isoformat()}
        if self.config.resource_types:
            type_filter = " && resource_type->slug.current in $types"
            params["types"] = self.config.resource_types

        query = (
            f'*[_type == "resource" && title != null && publish_date < now() '
            f"&& !resource_type->noIndex && publish_date > $since{type_filter}] "
            f"| order(publish_date desc) {{{RESOURCE_FIELDS}}}"
        )
        result = self._query(query, params)
        return [parse_article(item) for item in result]

    def fetch_by_slug(self, slug: str) -> Article | None:
        query = (
            '*[_type == "resource" && slug.current == $slug && publish_date < now() '
            f"&& !resource_type->noIndex][0]{{{RESOURCE_FIELDS}}}"
        )
        result = self._query(query, {"slug": slug})
        return parse_article(result) if result else None

    def _query(self, query: str, params: dict[str, Any] | None = None) -> Any:
        request_params = {"query": query}
        for key, value in (params or {}).items():
            request_params[f"${key}"] = json.dumps(value)
        response = self.client.get(self.endpoint, params=request_params)
        response.raise_for_status()
        payload = response.json()
        return payload["result"]


def parse_article(data: dict[str, Any]) -> Article:
    resource_type = data.get("resource_type") or {}
    authors = [
        Author(
            title=author.get("title") or "",
            slug=author.get("slug") or "",
            bio=author.get("author_bio") or [],
            image_url=author_image_url(author),
            image_alt=author_image_alt(author),
        )
        for author in data.get("author") or []
    ]
    publish_date = parse_datetime(data["publish_date"])
    slug = data["slug"].strip("/")
    content = article_content(data, resource_type.get("slug") or "")
    return Article(
        title=data["title"],
        slug=slug,
        url=f"https://corechristianity.com/resources/{slug}",
        publish_date=publish_date,
        resource_type=ResourceType(
            name=resource_type.get("name") or "",
            slug=resource_type.get("slug") or "",
        ),
        authors=authors,
        excerpt=article_excerpt(data, content),
        content=content,
        image_url=data.get("image") or "",
        image_alt=data.get("promo_image_alt") or "",
        image_credit=data.get("promo_image_credit") or [],
        topics=parse_topics(data),
    )


def parse_datetime(value: str) -> datetime:
    parsed = isoparse(value)
    return parsed if parsed.tzinfo else parsed.astimezone()


def article_content(data: dict[str, Any], resource_type_slug: str) -> list[dict[str, object]]:
    if resource_type_slug == "guides":
        return guide_content(data)
    return normalize_blocks(data.get("resource_content"))


def article_excerpt(
    data: dict[str, Any],
    content: list[dict[str, object]],
) -> list[dict[str, object]]:
    excerpt = normalize_blocks(data.get("excerpt"))
    if meaningful_block_text(excerpt):
        return excerpt
    return first_text_blocks(content, limit=2)


def guide_content(data: dict[str, Any]) -> list[dict[str, object]]:
    blocks: list[dict[str, object]] = []
    blocks.extend(
        block
        for block in normalize_blocks(data.get("intro_content"))
        if not is_blank_text_block(block)
    )
    download_block = guide_download_block(data.get("download"))
    if download_block:
        blocks.append(download_block)
    if blocks:
        blocks.append({"_type": "horizontal_rule"})

    for item in normalize_blocks(data.get("guide_body")):
        item_type = str(item.get("_type") or "")
        if item_type == "numbered_title" and item.get("title"):
            blocks.append(
                {
                    "_type": "block",
                    "style": "h2",
                    "children": [
                        {
                            "_type": "span",
                            "text": str(item["title"]).strip(),
                            "marks": [],
                        }
                    ],
                    "markDefs": [],
                }
            )
            continue
        if item_type != "insert_resource":
            blocks.append(item)
            continue
        resource = item.get("resource")
        if not isinstance(resource, dict):
            continue
        for block in normalize_blocks(resource.get("resource_content")):
            if is_blank_text_block(block):
                continue
            blocks.append(block)
    return blocks


def guide_download_block(download: object) -> dict[str, object] | None:
    if not isinstance(download, dict):
        return None
    url = str(download.get("url") or "")
    if not url:
        return None
    filename = str(download.get("originalFilename") or "PDF")
    return {
        "_type": "block",
        "style": "normal",
        "children": [
            {"_type": "span", "text": "Download PDF: ", "marks": []},
            {"_type": "span", "text": filename, "marks": ["download"]},
        ],
        "markDefs": [{"_key": "download", "_type": "link", "href": url}],
    }


def normalize_blocks(value: object) -> list[dict[str, object]]:
    return [item for item in value or [] if isinstance(item, dict)]


def first_text_blocks(
    blocks: list[dict[str, object]],
    *,
    limit: int,
) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for block in blocks:
        if block.get("_type") == "block" and meaningful_block_text([block]):
            result.append(block)
        if len(result) >= limit:
            break
    return result


def meaningful_block_text(blocks: list[dict[str, object]]) -> bool:
    text = " ".join(block_text(block) for block in blocks).strip()
    return bool(text.strip(" .\n\t\r"))


def block_text(block: dict[str, object]) -> str:
    children = block.get("children")
    if not isinstance(children, list):
        return ""
    return "".join(
        str(child.get("text") or "") for child in children if isinstance(child, dict)
    )


def is_blank_text_block(block: dict[str, object]) -> bool:
    if block.get("_type") != "block":
        return False
    return not block_text(block).strip()


def parse_topics(data: dict[str, Any]) -> list[Topic]:
    raw_topics = [data.get("primary_topic"), *(data.get("secondary_topics") or [])]
    topics: list[Topic] = []
    seen: set[str] = set()
    for raw_topic in raw_topics:
        if not isinstance(raw_topic, dict):
            continue
        title = raw_topic.get("title") or raw_topic.get("name") or ""
        slug = raw_topic.get("slug") or ""
        key = slug or title
        if not title or key in seen:
            continue
        topics.append(Topic(title=title, slug=slug))
        seen.add(key)
    return topics


def author_image_url(author: dict[str, Any]) -> str:
    for key in ("author_image", "image", "headshot"):
        image = author.get(key)
        if not isinstance(image, dict):
            continue
        asset = image.get("asset")
        if isinstance(asset, dict) and asset.get("url"):
            return str(asset["url"])
    return ""


def author_image_alt(author: dict[str, Any]) -> str:
    for key in ("author_image", "image", "headshot"):
        image = author.get(key)
        if isinstance(image, dict) and image.get("alt"):
            return str(image["alt"])
    return author.get("title") or ""
