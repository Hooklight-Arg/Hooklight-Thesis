import json
from pathlib import Path


EXTENSION = Path(__file__).resolve().parents[2] / "extensions" / "gmail"


def test_outlook_uses_shared_controller_and_existing_backend_in_both_variants():
    for path in (EXTENSION / "manifest.json", EXTENSION / "dev" / "manifest.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        assert "Gmail y Outlook" in manifest["name"]
        assert "Outlook web" in manifest["description"]
        assert manifest["version"] == "0.5.0"
        gmail, outlook = manifest["content_scripts"]
        assert gmail["matches"] == ["https://mail.google.com/*"]
        assert gmail["js"] == ["content.js"]
        assert set(outlook["matches"]) == {
            "https://outlook.office.com/*", "https://outlook.live.com/*",
        }
        assert outlook["js"] == ["outlook.js", "content.js"]
        for script in outlook["js"]:
            assert (EXTENSION / script).is_file()
        assert not outlook.get("all_frames")
    # Outlook is only a DOM adapter: authentication, plan, and quota enforcement
    # stay in the existing background/API flow.
    adapter = (EXTENSION / "outlook.js").read_text(encoding="utf-8")
    assert "fetch(" not in adapter
    assert "storage" not in adapter
    assert "sender_verification: 'unavailable'" in adapter
