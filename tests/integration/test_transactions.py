"""Integration tests: request transaction boundaries."""


import httpx

# --- request transaction boundary ---
#
# The default client uses a fresh request session, so this catches a missing
# commit in the production dependency.


async def test_writes_persist_across_requests(
    client: httpx.AsyncClient,
) -> None:
    """Signup in one request must be readable by a later, separate request.

    Both requests run on their own session, so the user row is only visible to
    the second one because get_session committed the first. Drop the commit and
    the signup is rolled back at session close, and the login 401s.
    """
    signup = await client.post(
        "/auth/signup", json={"email": "persist@example.com", "password": "s3cretpass"}
    )
    assert signup.status_code == 201, signup.text

    login = await client.post(
        "/auth/login",
        data={"username": "persist@example.com", "password": "s3cretpass"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["access_token"]
