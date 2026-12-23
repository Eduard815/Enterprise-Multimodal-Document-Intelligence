"""Download links of local-disk storage must work on whatever host and port the UI was opened on
(found when the real-corpus UI ran on port 8003 while PUBLIC_BASE_URL pointed to 8001)."""

from packages.storage.local import LocalObjectStorage


def test_links_are_relative_by_default(tmp_path):
    st = LocalObjectStorage(tmp_path, "s" * 32, "")
    st.put_bytes("t/a.png", b"png", "image/png")
    url = st.signed_get_url("t/a.png", 60)
    assert url.startswith("/v1/files/")
    assert st.resolve_token(url.removeprefix("/v1/files/")) == "t/a.png"


def test_an_explicit_public_address_is_used_as_given(tmp_path):
    st = LocalObjectStorage(tmp_path, "s" * 32, "https://docs.example.com/")
    assert st.signed_get_url("t/a.png", 60).startswith("https://docs.example.com/v1/files/")
