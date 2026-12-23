from fastapi import APIRouter

from app.api.v1 import records, sources

router = APIRouter(prefix="/api/v1")
router.include_router(sources.router)
router.include_router(records.router)
