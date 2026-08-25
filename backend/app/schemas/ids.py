"""Shared bounds for client-supplied database identifiers."""

from typing import Annotated

from pydantic import Field

# PostgreSQL ``INTEGER`` primary and foreign keys back the application's public
# resource ids. Rejecting a larger Python int at the request boundary prevents
# asyncpg from raising a database-binding error (and returning a 500).
MAX_DATABASE_ID = 2_147_483_647
DatabaseId = Annotated[int, Field(ge=1, le=MAX_DATABASE_ID)]
