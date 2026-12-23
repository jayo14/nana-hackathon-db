from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Principal, require
from app.models.enums import Role
from app.services import quality

router = APIRouter(prefix="/quality", tags=["quality"])


@router.get("/coverage")
def coverage(
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.READER)),
) -> dict:
    return quality.coverage(db)
