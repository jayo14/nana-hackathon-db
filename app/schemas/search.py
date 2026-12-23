from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year_from: int | None = None
    year_to: int | None = None
    states: list[str] = []
    result_types: list[Literal["first", "second", "third"]] = []


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    filters: SearchFilters = SearchFilters()
    include: list[Literal["teams", "people", "sources"]] = ["sources"]
    limit: int = Field(20, ge=1, le=100)
