"""Attachment data access."""

from collections.abc import Iterable
from typing import cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.models.attachment import Attachment


async def usage_for_user_locked(session: AsyncSession, user_id: int) -> tuple[int, int]:
    """Return attachment count and original-byte usage while holding the user lock.

    The lock serializes quota checks with reservation inserts for one user. The
    attachment aggregate deliberately includes pending, failed and unlinked
    rows: all can still own an original object and must not become a quota bypass.
    """
    await session.execute(select(User.id).where(User.id == user_id).with_for_update())
    result = await session.execute(
        select(func.count(Attachment.id), func.coalesce(func.sum(Attachment.size_bytes), 0)).where(
            Attachment.user_id == user_id
        )
    )
    count, size_bytes = result.one()
    return int(count), int(size_bytes)


async def create(
    session: AsyncSession,
    *,
    user_id: int,
    media_type: str,
    mime: str,
    size_bytes: int,
    original_key: str,
) -> Attachment:
    attachment = Attachment(
        user_id=user_id,
        media_type=media_type,
        status="pending",
        mime=mime,
        size_bytes=size_bytes,
        original_key=original_key,
    )
    session.add(attachment)
    await session.flush()
    return attachment


async def get(session: AsyncSession, attachment_id: int) -> Attachment | None:
    return await session.get(Attachment, attachment_id)


async def get_by_ids(
    session: AsyncSession, ids: Iterable[int]
) -> list[Attachment]:
    id_list = list(ids)
    if not id_list:
        return []
    result = await session.execute(
        select(Attachment).where(Attachment.id.in_(id_list))
    )
    return list(result.scalars().all())


async def list_for_posts(
    session: AsyncSession, post_ids: Iterable[int]
) -> dict[int, list[Attachment]]:
    """Map post_id -> attachments; mirrors count_likes_by_post to avoid N+1."""
    ids = list(post_ids)
    if not ids:
        return {}
    result = await session.execute(
        select(Attachment).where(Attachment.post_id.in_(ids))
    )
    rows = result.scalars().all()
    out: dict[int, list[Attachment]] = {}
    for a in rows:
        out.setdefault(a.post_id, []).append(a)  # type: ignore[arg-type]
    return out


async def list_for_comments(
    session: AsyncSession, comment_ids: Iterable[int]
) -> dict[int, list[Attachment]]:
    """Map comment_id -> attachments."""
    ids = list(comment_ids)
    if not ids:
        return {}
    result = await session.execute(
        select(Attachment).where(Attachment.comment_id.in_(ids))
    )
    rows = result.scalars().all()
    out: dict[int, list[Attachment]] = {}
    for a in rows:
        out.setdefault(a.comment_id, []).append(a)  # type: ignore[arg-type]
    return out


async def _claim(
    session: AsyncSession,
    ids: list[int],
    user_id: int,
    *,
    post_id: int | None = None,
    comment_id: int | None = None,
    message_id: int | None = None,
) -> list[Attachment]:
    """Link unlinked, user-owned attachments to a post, comment or message.

    Returns all fetched rows. Caller detects mismatch by comparing the returned
    set to the requested ids.
    """
    if not ids:
        return []
    result = await session.execute(select(Attachment).where(Attachment.id.in_(ids)))
    rows = list(result.scalars().all())
    for a in rows:
        if (
            a.user_id != user_id
            or a.post_id is not None
            or a.comment_id is not None
            or a.message_id is not None
        ):
            return rows  # service will detect the mismatch
        a.post_id = post_id
        a.comment_id = comment_id
        a.message_id = message_id
    await session.flush()
    return rows


async def claim_for_post(
    session: AsyncSession, ids: list[int], user_id: int, post_id: int
) -> list[Attachment]:
    return await _claim(session, ids, user_id, post_id=post_id)


async def claim_for_comment(
    session: AsyncSession, ids: list[int], user_id: int, comment_id: int
) -> list[Attachment]:
    return await _claim(session, ids, user_id, comment_id=comment_id)


async def claim_for_message(
    session: AsyncSession, ids: list[int], user_id: int, message_id: int
) -> list[Attachment]:
    return await _claim(session, ids, user_id, message_id=message_id)


async def set_ready(
    session: AsyncSession,
    attachment_id: int,
    *,
    display_key: str,
    thumbnail_key: str,
    width: int | None,
    height: int | None,
    duration_seconds: float | None,
) -> bool:
    """Mark processing complete; false means a cancellation deleted the row."""
    result = await session.execute(
        update(Attachment)
        .where(Attachment.id == attachment_id)
        .values(
            status="ready",
            display_key=display_key,
            thumbnail_key=thumbnail_key,
            width=width,
            height=height,
            duration_seconds=duration_seconds,
        )
    )
    await session.flush()
    return cast("CursorResult[object]", result).rowcount == 1


async def set_failed(session: AsyncSession, attachment_id: int) -> None:
    await session.execute(
        update(Attachment)
        .where(Attachment.id == attachment_id)
        .values(status="failed")
    )
    await session.flush()


async def get_unlinked_for_user_locked(
    session: AsyncSession, attachment_id: int, user_id: int
) -> Attachment | None:
    """Lock an owned unlinked attachment for cancellation."""
    attachment = await session.get(Attachment, attachment_id, with_for_update=True)
    if (
        attachment is None
        or attachment.user_id != user_id
        or attachment.post_id is not None
        or attachment.comment_id is not None
        or attachment.message_id is not None
    ):
        return None
    return attachment


async def delete(session: AsyncSession, attachment: Attachment) -> None:
    """Delete an already-authorized attachment row after object cleanup."""
    await session.delete(attachment)
    await session.flush()


def _attachment_keys(attachments: list[Attachment]) -> list[str]:
    return [
        k
        for a in attachments
        for k in [a.original_key, a.display_key, a.thumbnail_key]
        if k is not None
    ]


async def keys_for_post(session: AsyncSession, post_id: int) -> list[str]:
    result = await session.execute(select(Attachment).where(Attachment.post_id == post_id))
    return _attachment_keys(list(result.scalars().all()))


async def keys_for_comment(session: AsyncSession, comment_id: int) -> list[str]:
    result = await session.execute(
        select(Attachment).where(Attachment.comment_id == comment_id)
    )
    return _attachment_keys(list(result.scalars().all()))


async def list_for_messages(
    session: AsyncSession, message_ids: Iterable[int]
) -> dict[int, list[Attachment]]:
    """Map message_id -> attachments; one query per page, not per message."""
    ids = list(message_ids)
    if not ids:
        return {}
    result = await session.execute(
        select(Attachment).where(Attachment.message_id.in_(ids))
    )
    rows = result.scalars().all()
    out: dict[int, list[Attachment]] = {}
    for a in rows:
        out.setdefault(a.message_id, []).append(a)  # type: ignore[arg-type]
    return out


async def keys_for_message(session: AsyncSession, message_id: int) -> list[str]:
    result = await session.execute(
        select(Attachment).where(Attachment.message_id == message_id)
    )
    return _attachment_keys(list(result.scalars().all()))


async def list_unlinked_before(
    session: AsyncSession, before_epoch: float
) -> list[Attachment]:
    """Orphan sweep: attachments with no post/comment older than a timestamp."""
    from datetime import UTC, datetime

    cutoff = datetime.fromtimestamp(before_epoch, tz=UTC)
    result = await session.execute(
        select(Attachment).where(
            Attachment.post_id.is_(None),
            Attachment.comment_id.is_(None),
            # Without this a claimed message attachment looks unlinked and the
            # sweep would delete a file someone is still looking at.
            Attachment.message_id.is_(None),
            Attachment.created_at < cutoff,
        )
    )
    return list(result.scalars().all())
