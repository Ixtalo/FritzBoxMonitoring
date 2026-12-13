"""Tests for tools/screenshots.py (no playwright required)."""

import importlib.util
from pathlib import Path
import re

import pytest


_PATH = Path(__file__).resolve().parent.parent.parent / "tools" / "screenshots.py"
_spec = importlib.util.spec_from_file_location("screenshots_tool", _PATH)
shots = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shots)

README = """# Title

## Web app

Intro.

Pages: Overview, DSL,
Outages & SLA

Example systemd unit.

## Other
"""

SLUGS = ["overview", "dsl", "wlan"]


def _results():
    return [
        shots.PageResult("DSL", "dsl", "screenshot_dsl.jpg", [("Errors", "screenshot_dsl_errors.jpg")]),
        shots.PageResult("WLAN", "wlan", "screenshot_wlan.jpg", []),
    ]


class TestSlugify:
    """Label slugification."""

    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("Availability (SLA)", "availability_sla"),
            ("Details & Spectrum", "details_and_spectrum"),
            ("Smart Home", "smart_home"),
            ("  --Foo__Bar-- ", "foo_bar"),
        ],
    )
    def test_slugify(self, label, expected):
        assert shots.slugify(label) == expected


class TestFilename:
    """Screenshot file names."""

    def test_page(self):
        assert shots.screenshot_name("dsl") == "screenshot_dsl.jpg"

    def test_tab(self):
        assert shots.screenshot_name("dsl", "Errors") == "screenshot_dsl_errors.jpg"

    def test_english_only(self):
        assert shots.screenshot_name("outages", "Availability (SLA)") == "screenshot_outages_availability_sla.jpg"


class TestPages:
    """Page registry."""

    def test_order_and_titles(self):
        assert list(shots.PAGES)[:3] == ["overview", "dsl", "outages"]
        assert shots.PAGES["outages"] == ("Outages & SLA", "ausfaelle")
        assert shots.PAGES["quality"] == ("Data Quality", "datenqualitaet")

    def test_matches_app_spec(self):
        spec = shots.load_page_spec()
        assert [path for _, path in spec] == [url for _, url in shots.PAGES.values()]

    def test_english_titles_only(self):
        for slug, (title, _) in shots.PAGES.items():
            assert title.isascii(), slug


class TestSelectPages:
    """Page filtering."""

    def test_all(self):
        assert shots.select_pages(SLUGS, None) == SLUGS
        assert shots.select_pages(SLUGS, []) == SLUGS

    def test_subset_keeps_order(self):
        assert shots.select_pages(SLUGS, ["wlan", "dsl"]) == ["dsl", "wlan"]

    def test_unknown(self):
        with pytest.raises(ValueError, match="nope"):
            shots.select_pages(SLUGS, ["dsl", "nope"])


class TestReadmeBlock:
    """Rendering of the README block (highlights only)."""

    def test_content(self):
        block = shots.render_readme_block(_results(), highlights=["dsl"])
        assert block.startswith(shots.START_MARKER)
        assert block.rstrip().endswith(shots.END_MARKER)
        assert "Generated in demo mode by `tools/screenshots.py`." in block
        assert "#### DSL" in block
        assert "![DSL](docs/images/screenshot_dsl.jpg)" in block
        assert "All screenshots with short explanations: [docs/screenshots.md](docs/screenshots.md)" in block

    def test_only_highlights_no_tabs(self):
        block = shots.render_readme_block(_results(), highlights=["dsl"])
        assert "WLAN" not in block
        assert "<details>" not in block
        assert "screenshot_dsl_errors" not in block

    def test_default_highlights(self):
        assert list(shots.DEFAULT_HIGHLIGHTS) == ["overview", "dsl", "outages"]
        block = shots.render_readme_block(_results())
        assert "#### DSL" in block
        assert "#### WLAN" not in block

    def test_highlight_order_follows_argument(self):
        block = shots.render_readme_block(_results(), highlights=["wlan", "dsl"])
        assert block.index("#### WLAN") < block.index("#### DSL")


class TestGallery:
    """Rendering of docs/screenshots.md."""

    def test_structure(self):
        text = shots.render_gallery(_results(), seed=7)
        assert text.startswith("# ")
        assert "Generated in demo mode (seed 7) by `tools/screenshots.py`." in text
        assert "## DSL" in text
        assert "## WLAN" in text
        assert "### Errors" in text
        assert "![DSL](images/screenshot_dsl.jpg)" in text
        assert "![Errors](images/screenshot_dsl_errors.jpg)" in text
        assert "docs/" not in text

    def test_custom_img_dir(self):
        text = shots.render_gallery(_results(), seed=1, img_dir="../pics")
        assert "![DSL](../pics/screenshot_dsl.jpg)" in text

    def test_index_lists_pages(self):
        text = shots.render_gallery(_results(), seed=42)
        assert "- [DSL](#dsl)" in text
        assert "- [WLAN](#wlan)" in text

    def test_descriptions_used(self, monkeypatch):
        monkeypatch.setattr(shots, "DESCRIPTIONS", {"dsl": "Page text.", ("dsl", "errors"): "Tab text."})
        text = shots.render_gallery(_results(), seed=42)
        assert "Page text." in text
        assert "Tab text." in text
        assert text.index("## DSL") < text.index("Page text.") < text.index("![DSL]")
        assert text.index("### Errors") < text.index("Tab text.") < text.index("![Errors]")

    def test_missing_description_tolerated(self, monkeypatch):
        monkeypatch.setattr(shots, "DESCRIPTIONS", {})
        text = shots.render_gallery(_results(), seed=42)
        assert "## WLAN" in text
        assert "![WLAN](images/screenshot_wlan.jpg)" in text

    def test_describe(self, monkeypatch):
        monkeypatch.setattr(shots, "DESCRIPTIONS", {"dsl": "x", ("dsl", "errors"): "y"})
        assert shots.describe("dsl") == "x"
        assert shots.describe("dsl", "Errors") == "y"
        assert shots.describe("dsl", "Unknown") == ""

    def test_all_pages_described(self):
        for slug in shots.PAGES:
            assert shots.DESCRIPTIONS.get(slug), slug


class TestUpdateReadme:
    """README marker handling."""

    def test_insert_after_pages_paragraph(self):
        block = shots.render_readme_block(_results())
        out = shots.update_readme(README, block)
        assert "### Screenshots" in out
        head, _, tail = out.partition("### Screenshots")
        assert head.endswith("Outages & SLA\n\n")
        assert tail.rstrip().endswith("## Other") or "## Other" in tail
        assert out.index(shots.START_MARKER) < out.index("Example systemd unit.")

    def test_rest_unchanged(self):
        out = shots.update_readme(README, shots.render_readme_block(_results()))
        start = out.index("### Screenshots")
        end = out.index(shots.END_MARKER) + len(shots.END_MARKER)
        assert re.sub(r"\n{3,}", "\n\n", out[:start] + out[end:]) == README

    def test_replace_and_idempotent(self):
        first = shots.update_readme(README, shots.render_readme_block(_results()))
        again = shots.update_readme(first, shots.render_readme_block(_results()))
        assert again == first
        new = shots.update_readme(first, shots.render_readme_block(_results(), highlights=["wlan"]))
        assert new.count(shots.START_MARKER) == 1
        assert "#### DSL" not in new
        assert "#### WLAN" in new
        assert new.count("### Screenshots") == 1

    def test_missing_pages_paragraph(self):
        with pytest.raises(ValueError, match="Pages:"):
            shots.update_readme("# x\n", shots.render_readme_block(_results()))


class TestLoadPageSpec:
    """Page spec extraction from app.py."""

    def test_real_app(self):
        spec = shots.load_page_spec()
        assert spec[0] == ("Übersicht", "uebersicht")
        assert ("Datenqualität", "datenqualitaet") in spec
        assert len(spec) == 11


class TestBrowsersPath:
    """PLAYWRIGHT_BROWSERS_PATH fallback."""

    def test_sets_when_dir_exists(self, monkeypatch, tmp_path):
        (tmp_path / ".local/share/ms-playwright").mkdir(parents=True)
        monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
        monkeypatch.setattr(shots.Path, "home", lambda: tmp_path)
        shots.ensure_browsers_path()
        assert shots.os.environ["PLAYWRIGHT_BROWSERS_PATH"] == str(tmp_path / ".local/share/ms-playwright")

    def test_keeps_existing(self, monkeypatch, tmp_path):
        (tmp_path / ".local/share/ms-playwright").mkdir(parents=True)
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "/x")
        monkeypatch.setattr(shots.Path, "home", lambda: tmp_path)
        shots.ensure_browsers_path()
        assert shots.os.environ["PLAYWRIGHT_BROWSERS_PATH"] == "/x"

    def test_noop_when_dir_missing(self, monkeypatch, tmp_path):
        monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
        monkeypatch.setattr(shots.Path, "home", lambda: tmp_path)
        shots.ensure_browsers_path()
        assert "PLAYWRIGHT_BROWSERS_PATH" not in shots.os.environ


class TestRelDir:
    """Relative image directory computation."""

    def test_readme(self, tmp_path):
        assert shots.rel_dir(tmp_path / "README.md", tmp_path / "docs" / "images") == "docs/images"

    def test_gallery(self, tmp_path):
        assert shots.rel_dir(tmp_path / "docs" / "screenshots.md", tmp_path / "docs" / "images") == "images"

    def test_parent(self, tmp_path):
        assert shots.rel_dir(tmp_path / "docs" / "a" / "G.md", tmp_path / "docs" / "images") == "../images"
