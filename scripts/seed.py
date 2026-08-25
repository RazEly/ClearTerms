"""Cold-seed a running ClearTerms stack with users, forum activity and DMs.

    ./run.sh seed              # waits for the backend, then runs this
    ./run.sh seed --days 40    # extra args pass straight through

Or directly, against a stack that is already up:

    docker compose up -d db minio createbucket backend
    uv run --project backend python scripts/seed.py

Everything goes through the public HTTP API, so the seeded state is exactly
what the app would produce on its own: vote counters, anonymity masking and
notification rows all come from the services rather than from hand-written
rows. The corpus lives in ``seed_content.py``; the images in ``seed_images.py``.

Re-running is safe. Users that already exist are logged into instead of being
created, and a post whose title is already on the forum is skipped along with
its comments and votes.

Timestamps are the one thing the API cannot express: every write lands at
``now()``, which makes a freshly seeded forum look like it was typed in eight
seconds, because it was. So a final pass connects to Postgres directly and
spreads ``created_at`` over the last few weeks. It assigns times in ascending
id order per table, because every list here pages on ``(created_at, id)`` — if
the two disagree, a cursor can skip rows. ``--no-backdate`` skips the pass and
needs no database access.
"""

import argparse
import asyncio
import random
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

# Sibling imports: this is a standalone script run by path, not an installed
# package, so scripts/ is not on sys.path of its own accord.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from seed_content import (
    POSTS,
    THREADS,
    USERS,
    SeedComment,
    SeedMessage,
    SeedPost,
    SeedThread,
)
from seed_images import KINDS, render_png

REPO_ROOT = Path(__file__).resolve().parent.parent

# Fixed so a re-run picks the same "random" jitter and the forum does not
# reshuffle under you between runs.
RNG = random.Random(20260823)


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------


class ApiError(RuntimeError):
    pass


@dataclass
class Session:
    """One authenticated user."""

    index: int
    email: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


class Api:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        response = await self.client.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise ApiError(f"{method} {path} -> {response.status_code} {response.text}")
        return response

    async def post(self, path: str, session: Session | None = None, **kwargs) -> dict:
        headers = session.headers if session else {}
        return (await self._request("POST", path, headers=headers, **kwargs)).json()

    async def put(self, path: str, session: Session, **kwargs) -> dict:
        return (
            await self._request("PUT", path, headers=session.headers, **kwargs)
        ).json()

    async def get(self, path: str, session: Session, **kwargs) -> dict:
        return (
            await self._request("GET", path, headers=session.headers, **kwargs)
        ).json()


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


async def login(api: Api, email: str, password: str, max_wait: float) -> str:
    """Log in, waiting out the login rate limit if this run hit it.

    Login is throttled per client IP, and a re-run logs in every seed user from
    one address — enough to spend the budget on the second or third pass. The
    limiter is a fixed window, so ``Retry-After`` is an exact wait rather than a
    guess, and sitting it out is better than failing halfway through seeding.
    """
    while True:
        response = await api.client.post(
            "/auth/login", data={"username": email, "password": password}
        )
        if response.status_code == 200:
            return response.json()["access_token"]
        if response.status_code != 429:
            raise ApiError(
                f"{email} exists but the seed password does not work "
                f"({response.status_code}). Pass --password with the right one, "
                f"or seed a fresh database."
            )
        wait = float(response.headers.get("Retry-After", "60"))
        if wait > max_wait:
            raise ApiError(
                f"Login is rate-limited for another {wait:.0f}s, longer than the "
                f"{max_wait:.0f}s this run will wait. Re-run later, or raise "
                f"--login-wait."
            )
        print(f"    login rate-limited, waiting {wait:.0f}s")
        await asyncio.sleep(wait)


async def ensure_users(api: Api, password: str, max_wait: float) -> list[Session]:
    """Sign up each seed user, or log in if the email is already taken.

    Signup returns the JWT directly, so a first run never touches
    ``/auth/login`` and never spends the login rate-limit budget.
    """
    sessions: list[Session] = []
    for index, user in enumerate(USERS):
        payload = {"email": user.email, "password": password}
        response = await api.client.post("/auth/signup", json=payload)
        if response.status_code == 201:
            token = response.json()["access_token"]
            action = "created"
        elif response.status_code == 409:
            token = await login(api, user.email, password, max_wait)
            action = "exists"
        else:
            raise ApiError(f"signup {user.email} -> {response.status_code} {response.text}")

        sessions.append(Session(index=index, email=user.email, token=token))
        print(f"  user {user.email:32} {action}")
    return sessions


async def apply_preferences(api: Api, sessions: list[Session]) -> None:
    """Write each user's checklist. Absent categories default to enabled, so
    only the unchecked ones need a row."""
    for session in sessions:
        disabled = USERS[session.index].disabled_categories
        if not disabled:
            continue
        items = [{"category": c, "enabled": False} for c in disabled]
        await api.put("/preferences", session, json={"items": items})
    print(f"  preferences set for {sum(1 for u in USERS if u.disabled_categories)} users")


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


# Drawing is deterministic, so each kind is rendered once and the bytes reused.
# The *upload* cannot be reused: claiming links an attachment to exactly one
# post, comment or message, and a second claim on the same id is a 404.
_png_cache: dict[str, bytes] = {}


def _png(kind: str) -> bytes:
    if kind not in _png_cache:
        _png_cache[kind] = render_png(kind)
    return _png_cache[kind]


async def upload_image(api: Api, session: Session, kind: str, timeout: float) -> int:
    """Upload one generated image for this user and wait for processing.

    The backend stores the original synchronously and derives the display and
    thumbnail copies in a background task, so the attachment is ``pending`` on
    return. Posting a pending attachment works, but it renders as a blank frame
    until processing finishes — which defeats the point of seeding images, so
    this waits for ``ready``.
    """
    data = _png(kind)
    created = await api.post(
        "/forum/attachments",
        session,
        files={"file": (f"{kind}.png", data, "image/png")},
    )
    attachment_id = created["id"]

    deadline = asyncio.get_running_loop().time() + timeout
    status = created["status"]
    while status == "pending":
        if asyncio.get_running_loop().time() > deadline:
            raise ApiError(
                f"attachment {attachment_id} ({kind}) still pending after "
                f"{timeout:.0f}s — is the MinIO container up and the bucket created?"
            )
        await asyncio.sleep(0.5)
        status = (await api.get(f"/forum/attachments/{attachment_id}", session))["status"]

    if status != "ready":
        raise ApiError(f"attachment {attachment_id} ({kind}) finished as {status!r}")

    return attachment_id


# ---------------------------------------------------------------------------
# Timeline planning
#
# Times are planned up front so that content can be *created* in the order it
# will eventually claim, which keeps ids ascending with created_at.
# ---------------------------------------------------------------------------


@dataclass
class PlannedPost:
    spec: SeedPost
    created_at: datetime
    # (comment spec, planned time), already in thread order.
    comments: list[tuple[SeedComment, datetime]]


def plan_forum(now: datetime, days: int) -> list[PlannedPost]:
    """Spread posts over the window, then hang each comment off its own post.

    Posts are evenly spaced with jitter rather than uniformly random: an even
    spread is what a forum with steady traffic looks like, while uniform random
    times clump and leave visible gaps.
    """
    start = now - timedelta(days=days)
    span = (now - timedelta(hours=6)) - start
    step = span / max(len(POSTS) - 1, 1)

    planned: list[PlannedPost] = []
    for i, spec in enumerate(POSTS):
        post_time = start + step * i + timedelta(minutes=RNG.randint(0, 240))
        # A comment lands between 20 minutes and 3 days after its post, never in
        # the future, and each one after the last so a thread reads top-down.
        comments: list[tuple[SeedComment, datetime]] = []
        cursor = post_time
        for comment in spec.comments:
            gap = timedelta(minutes=RNG.randint(20, 3 * 24 * 60))
            cursor = min(cursor + gap, now - timedelta(minutes=5))
            comments.append((comment, cursor))
        planned.append(PlannedPost(spec=spec, created_at=post_time, comments=comments))
    return planned


@dataclass
class PlannedThread:
    spec: SeedThread
    created_at: datetime
    messages: list[tuple[SeedMessage, datetime]]


def plan_threads(now: datetime, days: int) -> list[PlannedThread]:
    """DM threads live in the recent half of the window — conversations are
    what a user checks today, so stale timestamps read wrong in the inbox."""
    start = now - timedelta(days=max(days // 2, 1))
    span = (now - timedelta(hours=2)) - start
    step = span / max(len(THREADS), 1)

    planned: list[PlannedThread] = []
    for i, spec in enumerate(THREADS):
        opened = start + step * i + timedelta(minutes=RNG.randint(0, 120))
        cursor = opened
        messages: list[tuple[SeedMessage, datetime]] = []
        for message in spec.messages:
            cursor = min(
                cursor + timedelta(minutes=RNG.randint(2, 180)),
                now - timedelta(minutes=3),
            )
            messages.append((message, cursor))
        planned.append(
            PlannedThread(spec=spec, created_at=opened, messages=messages)
        )
    return planned


# ---------------------------------------------------------------------------
# Forum
# ---------------------------------------------------------------------------


@dataclass
class Timeline:
    """Every id the seeder created, with the time it should end up carrying."""

    posts: dict[int, datetime] = field(default_factory=dict)
    comments: dict[int, datetime] = field(default_factory=dict)
    messages: dict[int, datetime] = field(default_factory=dict)
    conversations: dict[int, datetime] = field(default_factory=dict)
    # Conversation id -> time of its newest message, for last_message_at.
    conversation_last: dict[int, datetime] = field(default_factory=dict)


async def existing_posts(api: Api, session: Session) -> dict[str, int]:
    """Title -> id for everything already on the forum.

    Title is the dedupe key: the corpus has no ids of its own, and a re-run
    must not post the same thread twice. The ids matter as much as the titles —
    a post that is skipped still needs backdating, or the second run leaves it
    stamped with the first run's clock.
    """
    found: dict[str, int] = {}
    cursor: str | None = None
    while True:
        query = {"limit": 100} | ({"cursor": cursor} if cursor else {})
        page = await api.get("/forum/posts", session, params=query)
        for item in page["items"]:
            found.setdefault(item["title"], item["id"])
        cursor = page.get("next_cursor")
        if not cursor:
            return found


async def existing_comment_ids(api: Api, session: Session, post_id: int) -> list[int]:
    """Comment ids already under a post, oldest first — the order the corpus
    lists them in, so a partially seeded thread can resume by position."""
    ids: list[int] = []
    cursor: str | None = None
    while True:
        query = {"limit": 100} | ({"cursor": cursor} if cursor else {})
        page = await api.get(f"/forum/posts/{post_id}/comments", session, params=query)
        ids.extend(item["id"] for item in page["items"])
        cursor = page.get("next_cursor")
        if not cursor:
            return sorted(ids)


async def seed_forum(
    api: Api,
    sessions: list[Session],
    planned: list[PlannedPost],
    timeline: Timeline,
    image_timeout: float,
) -> None:
    already = await existing_posts(api, sessions[0])
    created = skipped = comment_count = vote_count = 0

    # Comments are created in global time order, not per post, so that comment
    # ids ascend with the timestamps they will be given.
    pending_comments: list[tuple[int, SeedComment, datetime]] = []

    for plan in planned:
        spec = plan.spec
        if spec.title in already:
            # Seen before: adopt the existing row into the timeline so it gets
            # backdated, resume its comment thread by position, and leave the
            # votes alone — a PUT that repeats the value a user already holds
            # clears it, so re-casting would undo the first run's votes.
            post_id = already[spec.title]
            timeline.posts[post_id] = plan.created_at
            prior = await existing_comment_ids(api, sessions[0], post_id)
            for comment_id, (_, when) in zip(prior, plan.comments, strict=False):
                timeline.comments[comment_id] = when
            for comment, when in plan.comments[len(prior) :]:
                pending_comments.append((post_id, comment, when))
            skipped += 1
            continue

        author = sessions[spec.author]
        attachment_ids = (
            [await upload_image(api, author, spec.image, image_timeout)]
            if spec.image
            else []
        )
        post = await api.post(
            "/forum/posts",
            author,
            json={
                "title": spec.title,
                "body": spec.body,
                "is_anonymous": spec.is_anonymous,
                "attachment_ids": attachment_ids,
            },
        )
        timeline.posts[post["id"]] = plan.created_at
        created += 1

        vote_count += await cast_votes(
            api, sessions, f"/forum/posts/{post['id']}/vote", spec.likes, spec.dislikes,
            author_index=spec.author,
        )
        for comment, when in plan.comments:
            pending_comments.append((post["id"], comment, when))

    for post_id, comment, when in sorted(pending_comments, key=lambda row: row[2]):
        author = sessions[comment.author]
        attachment_ids = (
            [await upload_image(api, author, comment.image, image_timeout)]
            if comment.image
            else []
        )
        row = await api.post(
            f"/forum/posts/{post_id}/comments",
            author,
            json={"body": comment.body, "attachment_ids": attachment_ids},
        )
        timeline.comments[row["id"]] = when
        comment_count += 1
        vote_count += await cast_votes(
            api,
            sessions,
            f"/forum/comments/{row['id']}/vote",
            comment.likes,
            comment.dislikes,
            author_index=comment.author,
        )

    print(
        f"  posts: {created} created, {skipped} already present · "
        f"comments: {comment_count} · votes: {vote_count}"
    )


async def cast_votes(
    api: Api,
    sessions: list[Session],
    path: str,
    likes: tuple[int, ...],
    dislikes: tuple[int, ...],
    author_index: int,
) -> int:
    """Vote as each listed user. Self-votes are dropped rather than rejected —
    the corpus lists them by index and it is easy to include the author by
    accident; the API would happily accept it, but nobody upvotes themselves."""
    count = 0
    for value, voters in ((1, likes), (-1, dislikes)):
        for voter in voters:
            if voter == author_index:
                continue
            await api.put(path, sessions[voter], json={"value": value})
            count += 1
    return count


# ---------------------------------------------------------------------------
# Direct messages
# ---------------------------------------------------------------------------


async def sent_message_ids(api: Api, session: Session, conversation_id: int) -> list[int]:
    """Ids already in a thread, oldest first.

    Thread pages read newest-first (the inbox wants the latest line, and the
    frontend reverses for display), so this walks the pages and flips the
    result — resuming a thread is a positional operation and needs the
    script's own order.
    """
    ids: list[int] = []
    cursor: str | None = None
    while True:
        query = {"limit": 100} | ({"cursor": cursor} if cursor else {})
        page = await api.get(
            f"/messages/conversations/{conversation_id}/messages",
            session,
            params=query,
        )
        ids.extend(item["id"] for item in page["items"])
        cursor = page.get("next_cursor")
        if not cursor:
            return sorted(ids)


async def seed_messages(
    api: Api,
    sessions: list[Session],
    planned: list[PlannedThread],
    timeline: Timeline,
    image_timeout: float,
) -> None:
    sent = 0
    opened: list[tuple[PlannedThread, int]] = []
    # Interleave sends across threads in time order so message ids ascend with
    # their planned timestamps.
    queued: list[tuple[int, SeedMessage, datetime, tuple[int, int]]] = []

    for plan in planned:
        first, second = plan.spec.participants
        # Idempotent by construction: the endpoint is get-or-create, keyed on
        # the canonical pair, so a re-run reopens the same thread.
        conversation = await api.post(
            "/messages/conversations",
            sessions[first],
            json={"recipient_email": sessions[second].email},
        )
        conversation_id = conversation["id"]
        opened.append((plan, conversation_id))
        timeline.conversations[conversation_id] = plan.created_at

        # A thread has no natural key to dedupe on, so resume by position:
        # whatever is already in it is taken to be the first N lines of the
        # script, and only the rest is sent. Those existing rows still get
        # their planned timestamps, so a resumed thread reads like one story.
        existing = await sent_message_ids(api, sessions[first], conversation_id)
        for message_id, (_, when) in zip(existing, plan.messages, strict=False):
            timeline.messages[message_id] = when
            timeline.conversation_last[conversation_id] = when

        for message, when in plan.messages[len(existing) :]:
            queued.append((conversation_id, message, when, (first, second)))

    for conversation_id, message, when, pair in sorted(queued, key=lambda row: row[2]):
        sender = sessions[pair[message.speaker]]
        attachment_ids = (
            [await upload_image(api, sender, message.image, image_timeout)]
            if message.image
            else []
        )
        row = await api.post(
            f"/messages/conversations/{conversation_id}/messages",
            sender,
            json={"body": message.body, "attachment_ids": attachment_ids},
        )
        timeline.messages[row["id"]] = when
        timeline.conversation_last[conversation_id] = when
        sent += 1

    # Open the threads on both sides, so nobody carries a badge by accident —
    # except in a thread flagged unread, where the last message's *recipient*
    # is the one side left with something waiting.
    unread = 0
    for plan, conversation_id in opened:
        first, second = plan.spec.participants
        pair = (first, second)
        if plan.spec.leave_unread:
            last_sender = pair[plan.spec.messages[-1].speaker]
            readers = [sessions[last_sender]]
            unread += 1
        else:
            readers = [sessions[first], sessions[second]]
        for reader in readers:
            await api.post(f"/messages/conversations/{conversation_id}/read", reader)

    print(
        f"  conversations: {len(planned)} · messages: {sent} · "
        f"{unread} left unread for the inbox badge"
    )


async def settle_notifications(api: Api, sessions: list[Session]) -> None:
    """Clear the bell for half the users.

    Every vote, comment and DM emitted a notification, so without this every
    account opens with an identical three-digit badge, which looks like a bug
    rather than a busy platform.
    """
    for session in sessions[: len(sessions) // 2]:
        await api.post("/notifications/read", session)
    print(f"  notifications: cleared for {len(sessions) // 2} of {len(sessions)} users")


# ---------------------------------------------------------------------------
# Backdating
# ---------------------------------------------------------------------------


def read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip("'\"")
    return values


def resolve_dsn(explicit: str | None) -> str:
    """Postgres DSN for the backdating pass.

    Defaults to the compose database on localhost, with the password taken from
    the repo-root ``.env`` that compose itself reads — so the common case needs
    no extra flag.
    """
    if explicit:
        return explicit.replace("postgresql+asyncpg://", "postgresql://")
    env = read_env_file(REPO_ROOT / ".env")
    password = env.get("POSTGRES_PASSWORD")
    if not password:
        raise SystemExit(
            "No POSTGRES_PASSWORD in ./.env and no --database-url given.\n"
            "Pass --database-url postgresql://user:pass@host:5432/clearterms, "
            "or re-run with --no-backdate."
        )
    return f"postgresql://clearterms:{password}@localhost:5432/clearterms"


def monotonic(rows: dict[int, datetime]) -> list[tuple[int, datetime]]:
    """Pair the k-th smallest id with the k-th earliest time.

    Creation order usually already matches, but this makes it true by
    construction: every list in the app pages on ``(created_at, id)``, and a
    row whose id and timestamp disagree with its neighbours can be stepped over
    by a cursor and simply never appear.
    """
    ids = sorted(rows)
    times = sorted(rows.values())
    return list(zip(ids, times, strict=True))


async def backdate(dsn: str, timeline: Timeline, now: datetime) -> None:
    import asyncpg  # imported here so --no-backdate needs no driver

    connection = await asyncpg.connect(dsn)
    try:
        for table, rows in (
            ("posts", timeline.posts),
            ("comments", timeline.comments),
            ("messages", timeline.messages),
            ("conversations", timeline.conversations),
        ):
            pairs = monotonic(rows)
            if not pairs:
                continue
            await connection.executemany(
                f"UPDATE {table} SET created_at = $2 WHERE id = $1", pairs
            )

        # The inbox sorts on this column, not on a join to the newest message,
        # so it has to move with the messages or every thread sorts as new.
        if timeline.conversation_last:
            await connection.executemany(
                "UPDATE conversations SET last_message_at = $2 WHERE id = $1",
                list(timeline.conversation_last.items()),
            )

        # Attachments are not paged anywhere, but a "posted 3 weeks ago" post
        # holding an image uploaded 10 seconds ago is visible in the admin view.
        await connection.execute(
            """
            UPDATE attachments a SET created_at = COALESCE(
                (SELECT p.created_at FROM posts p WHERE p.id = a.post_id),
                (SELECT c.created_at FROM comments c WHERE c.id = a.comment_id),
                (SELECT m.created_at FROM messages m WHERE m.id = a.message_id),
                a.created_at)
            """
        )

        # Notifications carry no id we learn over HTTP, so they are matched back
        # to the event that caused them through (kind, target_id): a vote points
        # at what was voted on, a comment at the comment, a DM at the message.
        events: dict[tuple[str, int], datetime] = {}
        for post_id, when in timeline.posts.items():
            events[("post_vote", post_id)] = when + timedelta(hours=3)
        for comment_id, when in timeline.comments.items():
            events[("comment_vote", comment_id)] = when + timedelta(hours=2)
            events[("post_comment", comment_id)] = when
        for message_id, when in timeline.messages.items():
            events[("dm", message_id)] = when

        existing = await connection.fetch(
            "SELECT id, kind, target_id FROM notifications"
        )
        matched = {
            row["id"]: min(events[(row["kind"], row["target_id"])], now)
            for row in existing
            if (row["kind"], row["target_id"]) in events
        }
        if matched:
            await connection.executemany(
                "UPDATE notifications SET created_at = $2 WHERE id = $1",
                monotonic(matched),
            )
        print(
            f"  backdated {len(timeline.posts)} posts, {len(timeline.comments)} "
            f"comments, {len(timeline.messages)} messages, {len(matched)} notifications"
        )
    finally:
        await connection.close()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


async def run(args: argparse.Namespace) -> None:
    now = datetime.now(UTC)
    timeline = Timeline()

    async with httpx.AsyncClient(base_url=args.base_url, timeout=60.0) as client:
        api = Api(client)
        try:
            health = await client.get("/health")
            health.raise_for_status()
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise SystemExit(
                f"Cannot reach the backend at {args.base_url} ({exc}).\n"
                f"Start it with: docker compose up -d db minio createbucket backend"
            ) from None

        print("users")
        sessions = await ensure_users(api, args.password, args.login_wait)
        await apply_preferences(api, sessions)

        print("forum")
        await seed_forum(
            api, sessions, plan_forum(now, args.days), timeline, args.image_timeout
        )

        print("messages")
        await seed_messages(
            api, sessions, plan_threads(now, args.days), timeline, args.image_timeout
        )
        await settle_notifications(api, sessions)

    if args.backdate:
        print("backdating")
        await backdate(resolve_dsn(args.database_url), timeline, now)

    print(
        f"\nDone. Sign in at {args.web_url} as any of:\n"
        + "\n".join(f"  {u.email} / {args.password}" for u in USERS[:3])
        + f"\n  (…and {len(USERS) - 3} more, same password)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000",
        help="Backend root. The compose backend publishes 8000; the web app's "
        "/api prefix is added by its own proxy and is not used here.",
    )
    parser.add_argument(
        "--web-url",
        default="http://localhost:5173",
        help="Only used for the sign-in hint printed at the end.",
    )
    parser.add_argument(
        "--password",
        default="clearterms-demo-1",
        help="Password for every seeded account (min 8 chars).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=21,
        help="How far back the oldest post is dated.",
    )
    parser.add_argument(
        "--login-wait",
        type=float,
        default=330.0,
        help="Longest wait, in seconds, for the login rate limit on a re-run. "
        "The limiter's window is 300s, so the default sits just past it.",
    )
    parser.add_argument(
        "--image-timeout",
        type=float,
        default=30.0,
        help="Seconds to wait for an uploaded image to finish processing.",
    )
    parser.add_argument(
        "--database-url",
        help="Postgres DSN for backdating. Defaults to the compose database, "
        "with the password read from ./.env.",
    )
    parser.add_argument(
        "--no-backdate",
        dest="backdate",
        action="store_false",
        help="Skip the timestamp pass. Needs no database access; everything "
        "will be dated to the moment it was seeded.",
    )
    parser.add_argument(
        "--preview-images",
        action="store_true",
        help="Write the generated images to ./seed-preview/ and exit.",
    )
    args = parser.parse_args()

    if args.preview_images:
        out = REPO_ROOT / "seed-preview"
        out.mkdir(exist_ok=True)
        for kind in KINDS:
            (out / f"{kind}.png").write_bytes(render_png(kind))
        print(f"wrote {len(KINDS)} images to {out}")
        return

    if len(args.password) < 8:
        raise SystemExit("--password must be at least 8 characters")

    asyncio.run(run(args))


if __name__ == "__main__":
    main()
