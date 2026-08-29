"""Shared factories for the integration tier: request helpers + bodies."""


from typing import Any

import httpx

POST_BODY = {"title": "Sneaky arbitration clause", "body": "Section 12 forces arbitration."}

ANALYZE_BODY = {"text": "You agree to binding arbitration.", "url": "https://ex.test/tos"}

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
    b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
    b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


async def create_post(client: httpx.AsyncClient, headers: dict) -> int:
    resp = await client.post("/forum/posts", json=POST_BODY, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def create_comment(
    client: httpx.AsyncClient, headers: dict, post_id: int, body: str
) -> int:
    resp = await client.post(
        f"/forum/posts/{post_id}/comments", json={"body": body}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def create_post_and_comment(
    client: httpx.AsyncClient, headers: dict
) -> tuple[int, int]:
    post_id = await create_post(client, headers)
    comment_id = await create_comment(client, headers, post_id, "original")
    return post_id, comment_id


async def create_conversation(
    client: httpx.AsyncClient, headers: dict, recipient_email: str
) -> int:
    response = await client.post(
        "/messages/conversations",
        json={"recipient_email": recipient_email},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def upload_png(
    client: httpx.AsyncClient, headers: dict
) -> tuple[int, dict[str, Any]]:
    response = await client.post(
        "/forum/attachments",
        files={"file": ("test.png", TINY_PNG, "image/png")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["id"], body


async def fetch_two_cursor_pages(
    client: httpx.AsyncClient, path: str, headers: dict
) -> tuple[dict[str, Any], dict[str, Any]]:
    first_response = await client.get(path, params={"limit": 2}, headers=headers)
    assert first_response.status_code == 200, first_response.text
    first = first_response.json()
    assert first["next_cursor"] is not None
    second_response = await client.get(
        path,
        params={"limit": 2, "cursor": first["next_cursor"]},
        headers=headers,
    )
    assert second_response.status_code == 200, second_response.text
    second = second_response.json()
    assert second["next_cursor"] is None
    return first, second
