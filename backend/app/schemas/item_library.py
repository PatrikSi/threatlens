from datetime import datetime

from pydantic import BaseModel

from app.schemas.item import ItemListEntry


class ItemLibraryPage(BaseModel):
    items: list[ItemListEntry]
    current_cursor: str
    next_cursor: str | None
    as_of: datetime
    page_size: int
