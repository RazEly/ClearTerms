"""Unit tests: every API route commits before its response is sent.

The race this guards against is not reproducible in a test — its width is one
fsync, so it never loses on a fast local disk and loses every time on a slow
one. What is testable is the wiring: a router declared without
``route_class=CommittingRoute`` silently falls back to committing in dependency
teardown, which FastAPI runs *after* it has already sent the response (see
``app/api/route.py``).
"""

from collections.abc import Iterator

from fastapi.routing import APIRoute
from starlette.routing import Router

from app.api import api_router
from app.api.route import CommittingRoute


def _api_routes(router: Router) -> Iterator[APIRoute]:
    """Every APIRoute under ``router``, descending into included routers.

    ``include_router`` nests rather than copying: the top level is a list of
    ``_IncludedRouter`` wrappers, each pointing at the real router through
    ``original_router``, and none of the actual routes live at the top.
    """
    for route in router.routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from _api_routes(included)
        elif isinstance(route, APIRoute):
            yield route


def test_every_route_commits_before_responding() -> None:
    routes = list(_api_routes(api_router))
    assert routes, "walked the router tree and found no routes — the walk is wrong"

    plain = sorted(
        f"{sorted(r.methods or [])} {r.path}"
        for r in routes
        if not isinstance(r, CommittingRoute)
    )
    assert plain == [], (
        f"routes not using CommittingRoute: {plain}. Add "
        f"route_class=CommittingRoute to the router that declares them."
    )
