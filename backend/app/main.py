from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings
from .sample import SAMPLE
from .schemas import Sample


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="DiffProof")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/sample")
    async def sample_metadata() -> Sample:
        """Preview synthetic PR metadata without contacting GitHub or a model."""
        return SAMPLE

    return app


app = create_app(Settings())
