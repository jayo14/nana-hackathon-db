from fastapi import APIRouter

from app.api.v1 import intelligence, records, reviews, sources

router = APIRouter(prefix="/api/v1")
router.include_router(sources.router)
router.include_router(reviews.router)
router.include_router(intelligence.router)
router.include_router(records.router)
