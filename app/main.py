from fastapi import FastAPI

from app.api.v1.router import router as api_v1
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.security import parse_keys


def create_app() -> FastAPI:
    parse_keys(get_settings().api_keys)  # fail at startup on a malformed entry
    app = FastAPI(title="Nigerian Hackathon Intelligence", version="0.1.0")
    register_error_handlers(app)
    app.include_router(api_v1)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
