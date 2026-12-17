from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings
from .routes import analyses, error
from .sample import SAMPLE
from .schemas import Sample


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="DiffProof")
    app.include_router(analyses(settings))

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return error(
            422,
            "INVALID_INPUT",
            "Provide a public https://github.com/owner/repo/pull/number URL.",
        )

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
