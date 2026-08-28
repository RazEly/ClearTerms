"""Tests for browser-facing signed media URLs."""

from app.core.storage import _with_media_prefix


def test_media_proxy_prefix_does_not_change_the_signed_object_path_or_query() -> None:
    signed_url = (
        "http://app.example/clearterms-media/attachments/5/display.webp?"
        "X-Amz-SignedHeaders=host&X-Amz-Signature=abc%2F123"
    )

    assert _with_media_prefix(signed_url, "/media") == (
        "http://app.example/media/clearterms-media/attachments/5/display.webp?"
        "X-Amz-SignedHeaders=host&X-Amz-Signature=abc%2F123"
    )


def test_empty_media_prefix_leaves_direct_signed_url_unchanged() -> None:
    signed_url = "http://app.example/clearterms-media/attachments/5/display.webp?sig=abc"

    assert _with_media_prefix(signed_url, "") == signed_url
