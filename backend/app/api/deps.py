"""Shared FastAPI dependencies: db session and authenticated user."""

from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from typing import Annotated

from fastapi import Depends, HTTPException, Path, Query, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.engine import get_session
from app.models import User
from app.schemas.ids import MAX_DATABASE_ID
from app.schemas.pagination import decode_cursor, decode_id_cursor
from app.services import auth as auth_service
from app.services import rate_limit as rate_limit_service
from app.services.exceptions import InvalidTokenError


async def _request_session(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncSession:
    """The request's session, also parked on ``request.state`` so
    ``api/route.py::CommittingRoute`` can commit it before the response is sent.
    Read that module for why the commit cannot wait for dependency teardown."""
    request.state.db_session = session
    return session


SessionDep = Annotated[AsyncSession, Depends(_request_session)]
# Keep externally supplied ids in the range of the PostgreSQL INTEGER columns
# that store them. Without this, a huge path value parses as a Python int and
# asyncpg raises while binding it to an INTEGER query parameter.
ResourceId = Annotated[int, Path(ge=1, le=MAX_DATABASE_ID)]


@dataclass
class PageParams:
    """Decoded keyset paging inputs for a list route: a clamped page size and
    the optional ``(created_at, id)`` cursor. Decoding a malformed cursor is a
    400 here so services stay free of HTTP concerns and only see the tuple.
    """

    limit: int
    cursor: tuple[datetime, int] | None


def page_params(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> PageParams:
    if cursor is None:
        return PageParams(limit=limit, cursor=None)
    try:
        return PageParams(limit=limit, cursor=decode_cursor(cursor))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid cursor") from None


PageParamsDep = Annotated[PageParams, Depends(page_params)]


@dataclass
class IdPageParams:
    """Paging inputs for a list whose rows have no timestamp, so the cursor is
    the last row's id alone (see app.schemas.pagination)."""

    limit: int
    cursor: int | None


def id_page_params(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query()] = None,
) -> IdPageParams:
    if cursor is None:
        return IdPageParams(limit=limit, cursor=None)
    try:
        return IdPageParams(limit=limit, cursor=decode_id_cursor(cursor))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid cursor") from None


IdPageParamsDep = Annotated[IdPageParams, Depends(id_page_params)]

# Declares the OAuth2 password flow in OpenAPI (Swagger's Authorize button
# works) and 401s on a missing/malformed Authorization header.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

_UNAUTHORIZED = HTTPException(
    status_code=401,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    session: SessionDep,
    token: Annotated[str, Depends(oauth2_scheme)],
) -> User:
    user_id = get_token_user_id(token)
    user = await auth_service.get_user_by_id(session, user_id)
    if user is None:
        raise _UNAUTHORIZED
    return user


def get_token_user_id(token: Annotated[str, Depends(oauth2_scheme)]) -> int:
    """Authenticate the JWT without opening a request database session.

    The rate limiter commits through its own session. Resolving a user row
    before it runs would make every concurrent request hold a request-pool
    connection while waiting for a second connection, which can deadlock under
    load. ``CurrentUserDep`` still checks that the user exists before a route
    performs any business action.
    """
    try:
        return auth_service.decode_access_token(token)
    except InvalidTokenError:
        raise _UNAUTHORIZED from None


CurrentUserDep = Annotated[User, Depends(get_current_user)]
CurrentUserIdDep = Annotated[int, Depends(get_token_user_id)]


def client_ip(request: Request) -> str:
    """Return the rate-limit identity for a direct client or trusted proxy.

    ``X-Forwarded-For`` is used only when the deployment explicitly opts in.
    The Compose nginx proxy replaces that header with its own peer address, so
    callers cannot select a bucket themselves. Reject malformed and chained
    values rather than treating an unverified value as an address.
    """
    direct_ip = request.client.host if request.client else "unknown"
    if not settings.trust_proxy_headers:
        return direct_ip

    forwarded_for = request.headers.get("x-forwarded-for")
    if not forwarded_for or "," in forwarded_for:
        return direct_ip
    try:
        return str(ip_address(forwarded_for.strip()))
    except ValueError:
        return direct_ip


ClientIpDep = Annotated[str, Depends(client_ip)]


async def rate_limit_login(ip: ClientIpDep) -> None:
    """Throttle login by client IP — caps credential brute-force."""
    await rate_limit_service.enforce(
        "login",
        ip,
        settings.rate_limit_login_max,
        settings.rate_limit_login_window_seconds,
    )


async def rate_limit_signup(ip: ClientIpDep) -> None:
    """Throttle unauthenticated account creation by client IP."""
    await rate_limit_service.enforce(
        "signup",
        ip,
        settings.rate_limit_signup_max,
        settings.rate_limit_signup_window_seconds,
    )


async def rate_limit_analyze(user_id: CurrentUserIdDep) -> None:
    """Throttle /analyze by user — caps expensive LLM calls (cost/DoS)."""
    await rate_limit_service.enforce(
        "analyze",
        str(user_id),
        settings.rate_limit_analyze_max,
        settings.rate_limit_analyze_window_seconds,
    )


async def rate_limit_send_message(user_id: CurrentUserIdDep) -> None:
    """Throttle DM sends by sender — caps flooding a thread."""
    await rate_limit_service.enforce(
        "message",
        str(user_id),
        settings.rate_limit_message_max,
        settings.rate_limit_message_window_seconds,
    )


async def rate_limit_start_conversation(user_id: CurrentUserIdDep) -> None:
    """Throttle opening threads by sender — caps mass unsolicited DMs.

    Keyed on the sender, not the (sender, recipient) pair: a pair key would let
    one account open a thread with every user in the system and still be inside
    its budget, which is the spam shape that matters here.
    """
    await rate_limit_service.enforce(
        "conversation",
        str(user_id),
        settings.rate_limit_conversation_max,
        settings.rate_limit_conversation_window_seconds,
    )


async def _rate_limit_user(scope: str, user_id: int, maximum: int, window: int) -> None:
    await rate_limit_service.enforce(scope, str(user_id), maximum, window)


async def rate_limit_upload(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "upload", user_id, settings.rate_limit_upload_max, settings.rate_limit_upload_window_seconds
    )


async def rate_limit_post(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "post", user_id, settings.rate_limit_post_max, settings.rate_limit_post_window_seconds
    )


async def rate_limit_comment(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "comment", user_id, settings.rate_limit_comment_max, settings.rate_limit_comment_window_seconds
    )


async def rate_limit_vote(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "vote", user_id, settings.rate_limit_vote_max, settings.rate_limit_vote_window_seconds
    )


async def rate_limit_forum_mutation(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "forum_mutation",
        user_id,
        settings.rate_limit_forum_mutation_max,
        settings.rate_limit_forum_mutation_window_seconds,
    )


async def rate_limit_state_write(user_id: CurrentUserIdDep) -> None:
    await _rate_limit_user(
        "state_write",
        user_id,
        settings.rate_limit_state_write_max,
        settings.rate_limit_state_write_window_seconds,
    )
