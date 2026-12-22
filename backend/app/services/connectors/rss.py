from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from app.services.connectors.base import Connector, NormalizedItem
from app.services.feed_input import FeedInputError, parse_feed_document

# Preserve the connector's public exception contract for existing workers.
RSSFeedParseError = FeedInputError


class RSSConnector(Connector):
    name = "rss"

    def poll(self, source_config: dict[str, Any], cursor: dict[str, Any] | None) -> tuple[list[NormalizedItem], dict[str, Any] | None]:
        _ = cursor
        body = source_config.get("body", b"")
        parsed = parse_feed_document(body)
        out: list[NormalizedItem] = []

        for entry in parsed.entries:
            guid = entry.get("id") or entry.get("guid")
            url = entry.get("link")
            title = (entry.get("title") or "(untitled)").strip()
            summary = entry.get("summary") or entry.get("description")
            published_at = _parse_datetime(entry, "published")
            fallback = published_at is None
            if fallback:
                published_at = _parse_datetime(entry, "updated")
            out.append(
                NormalizedItem(
                    guid=guid,
                    url=url,
                    title=title,
                    summary=summary,
                    published_at=published_at,
                    publication_is_fallback=fallback and published_at is not None,
                    raw=dict(entry) if hasattr(entry, "keys") else None,
                )
            )

        return out, None

    def supports_fulltext(self) -> bool:
        return True

    def fetch_fulltext(self, item: NormalizedItem):
        _ = item
        return None


def _parse_datetime(entry: Any, field: str) -> datetime | None:
    parsed = entry.get(f"{field}_parsed")
    if parsed is not None:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except Exception:
            pass

    date_value = entry.get(field)
    if date_value:
        try:
            dt = parsedate_to_datetime(date_value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            return None

    return None
