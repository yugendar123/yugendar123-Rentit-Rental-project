def test_favicon_is_served_and_linked(make_client):
    with make_client() as client:
        page = client.get("/")
        icon = client.get("/favicon.ico")

    assert page.status_code == 200
    assert 'rel="icon" type="image/svg+xml" href="/favicon.ico"' in page.text
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in icon.text
