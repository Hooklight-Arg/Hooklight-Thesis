from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.main import app


class AssetReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attribute = {"script": "src", "link": "href"}.get(tag)
        url = dict(attrs).get(attribute) if attribute else None
        if url:
            parsed = urlsplit(url)
            if not parsed.scheme and not parsed.netloc:
                self.urls.add(url)


@pytest.mark.parametrize("page", ["/operator/", "/partner/", "/intake/intake.html"])
def test_panel_assets_are_served(page):
    client = TestClient(app)
    response = client.get(page)
    assert response.status_code == 200
    references = AssetReferences()
    references.feed(response.text)
    assert references.urls
    failed = {}
    for reference in sorted(references.urls):
        asset = urljoin(page, reference)
        status = client.get(asset, follow_redirects=False).status_code
        if status != 200:
            failed[asset] = status
    assert failed == {}
