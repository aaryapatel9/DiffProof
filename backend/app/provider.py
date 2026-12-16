"""Boundary for structured responses from the future hosted model adapter."""

from typing import Protocol, TypeVar

from .schemas import Contract

T = TypeVar("T", bound=Contract)


class StructuredProvider(Protocol):
    async def generate(
        self, *, system: str, payload: dict[str, object], schema: type[T]
    ) -> T:
        """Validate the provider's JSON with schema.model_validate_json."""
        ...
