"""Security regressions for resources with sequential, guessable identifiers.

These checks intentionally use separate accounts and the real Postgres-backed
HTTP stack.  A 404 is part of the contract for private resources: returning a
403 would confirm that a guessed conversation or attachment exists.
"""

import httpx
import pytest

from tests.conftest import signup_headers
from tests.integration.factories import TINY_PNG

pytestmark = pytest.mark.security


async def test_outsider_cannot_enumerate_private_conversation_or_media(
    client: httpx.AsyncClient, fake_storage: dict[str, bytes]
) -> None:
    """Neither a private thread nor its uploaded media may disclose existence."""
    alice = await signup_headers(client, "security-alice@example.com")
    bob = await signup_headers(client, "security-bob@example.com")
    mallory = await signup_headers(
        client, "security-mallory@example.com"
    )

    conversation = await client.post(
        "/messages/conversations",
        json={"recipient_email": "security-bob@example.com"},
        headers=alice,
    )
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    upload = await client.post(
        "/forum/attachments",
        files={"file": ("private.png", TINY_PNG, "image/png")},
        headers=alice,
    )
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]

    sent = await client.post(
        f"/messages/conversations/{conversation_id}/messages",
        json={"body": "private", "attachment_ids": [attachment_id]},
        headers=alice,
    )
    assert sent.status_code == 201, sent.text

    # The recipient can read both resources; an unrelated account gets no
    # existence oracle through either the message or attachment routes.
    assert (
        await client.get(
            f"/messages/conversations/{conversation_id}", headers=bob
        )
    ).status_code == 200
    assert (
        await client.get(
            f"/forum/attachments/{attachment_id}", headers=bob
        )
    ).status_code == 200

    probes = [
        await client.get(
            f"/messages/conversations/{conversation_id}", headers=mallory
        ),
        await client.get(
            f"/messages/conversations/{conversation_id}/messages", headers=mallory
        ),
        await client.post(
            f"/messages/conversations/{conversation_id}/read", headers=mallory
        ),
        await client.get(
            f"/forum/attachments/{attachment_id}", headers=mallory
        ),
    ]
    assert [response.status_code for response in probes] == [404, 404, 404, 404]


async def test_cross_account_attachment_claim_does_not_publish_the_upload(
    client: httpx.AsyncClient, fake_storage: dict[str, bytes]
) -> None:
    """An attacker cannot attach another user's pending upload to a public post."""
    alice = await signup_headers(client, "claim-alice@example.com")
    mallory = await signup_headers(
        client, "claim-mallory@example.com"
    )
    upload = await client.post(
        "/forum/attachments",
        files={"file": ("private.png", TINY_PNG, "image/png")},
        headers=alice,
    )
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]

    attempt = await client.post(
        "/forum/posts",
        json={
            "title": "attempted attachment theft",
            "body": "should not be created with Alice's upload",
            "attachment_ids": [attachment_id],
        },
        headers=mallory,
    )
    assert attempt.status_code == 404

    # The failed claim must be atomic: the uploader still owns a private,
    # unlinked attachment and the attacker cannot retrieve it.
    assert (
        await client.get(
            f"/forum/attachments/{attachment_id}", headers=alice
        )
    ).status_code == 200
    assert (
        await client.get(
            f"/forum/attachments/{attachment_id}", headers=mallory
        )
    ).status_code == 404
