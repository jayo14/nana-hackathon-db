import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.records import view
from app.core.database import get_db
from app.core.security import Principal, require
from app.models.enums import EventFormat, Role
from app.schemas.search import SearchRequest
from app.services import intelligence, listing, search

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


@router.post("/search")
def intelligence_search(
    payload: SearchRequest,
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.READER)),
) -> dict:
    return search.search(db, payload)


@router.get("/hackathons")
def hackathons(
    name: str | None = None,
    state: str | None = Query(None, description="For example Lagos"),
    year: int | None = None,
    event_format: EventFormat | None = Query(None, alias="format"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.READER)),
) -> dict:
    """Editions newest first, each with its entries, winners, prizes and stated reasons."""
    return listing.hackathons(
        db,
        name=name,
        state=state,
        year=year,
        event_format=event_format,
        limit=limit,
        offset=offset,
    )


@router.get("/recurring-winners")
def recurring_winners(
    year_from: int | None = Query(None, alias="from"),
    year_to: int | None = Query(None, alias="to"),
    minimum_wins: int = Query(2, ge=0, description="Counts verified overall wins only"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.READER)),
) -> dict:
    items = intelligence.recurring_winners(db, year_from, year_to, minimum_wins, limit)
    return {
        "items": items,
        "meta": {
            "total": len(items),
            "filters": {"from": year_from, "to": year_to, "minimum_wins": minimum_wins},
        },
    }


@router.get("/competition-history/{hackathon_id}")
def competition_history(
    hackathon_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    view(db, "hackathon", hackathon_id, principal)
    return {"items": intelligence.competition_history(db, hackathon_id)}
