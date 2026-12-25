"""Release label must have one source and match the changelog."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def test_release_ui_version_has_single_source():
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    versions = re.findall(r'(?m)^const APP_VERSION = "(\d+\.\d+)";$', js)
    assert len(versions) == 1
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    releases = re.findall(r"(?m)^\| (\d+\.\d+) \| v\d+\.\d+", changelog)
    assert releases and versions[0] == releases[-1]
    assert 'class="version-tag">v${APP_VERSION}' in js
    assert 'VERSION ${APP_VERSION}</span>' in js
    assert not re.search(r"(?i)\b(?:version\s+|v)\d+\.\d+\b", js)
