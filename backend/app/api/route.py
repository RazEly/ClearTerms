"""Route class that commits the request's transaction before the response is sent.

FastAPI tears down dependencies-with-yield *after* the response has already gone
out. In ``fastapi/routing.py`` the endpoint runs and the response is sent inside
the same ``async with AsyncExitStack() as request_stack`` block that owns those
dependencies::

    async with AsyncExitStack() as request_stack:      # yield-deps live here
        async with AsyncExitStack() as function_stack:
            response = await f(request)
        await response(scope, receive, send)           # response sent
    # request_stack unwinds here -> get_session's commit

``get_session`` commits in that teardown, so a client can hold a ``201`` naming a
freshly created id while the row is still uncommitted. A follow-up request that
lands inside the window sees nothing and 404s — a read-after-write failure whose
width is however long ``COMMIT`` takes to reach disk, which means it never
reproduces on a fast local disk and reproduces every time on a slow one.

The handler returned below runs as ``f``, inside ``function_stack``, which exits
*before* the response is sent. Committing here closes the window for every write
route at once, rather than leaving each service to remember (the way
``services/forum.py::upload_attachment`` has to for its background task).

The commit in ``get_session`` stays as the backstop for anything not routed
through here, and re-committing a session with no open transaction is a no-op.
"""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute


class CommittingRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def commit_before_send(request: Request) -> Response:
            # The response is fully serialized by now, so expiring ORM state on
            # commit cannot affect what the client receives.
            response = await handler(request)
            session = getattr(request.state, "db_session", None)
            # Routes with no session dependency, and reads that never opened a
            # transaction, have nothing to commit.
            if session is not None and session.in_transaction():
                await session.commit()
            return response

        return commit_before_send
