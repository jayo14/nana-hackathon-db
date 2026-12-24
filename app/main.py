from fastapi import Depends, FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.router import router as api_v1
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import register_error_handlers
from app.core.security import parse_keys
from app.models import Hackathon


def create_app() -> FastAPI:
    parse_keys(get_settings().api_keys)  # fail at startup on a malformed entry
    app = FastAPI(title="Nigerian Hackathon Intelligence", version="0.1.0")
    register_error_handlers(app)
    app.include_router(api_v1)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["system"])
    def ready(db: Session = Depends(get_db)) -> dict[str, str]:
        """Fails unless the migrated database answers."""
        db.execute(select(Hackathon.id).limit(1))
        return {"status": "ready"}

    return app


app = create_app()
