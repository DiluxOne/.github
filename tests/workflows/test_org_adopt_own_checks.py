"""#2078: a repository's list of required checks is applied when a push to
main changes it in repos.yml. The list itself (C1) is read from repos.yml by
the entry's place, since the repository is private and its name is not
written here."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

PHP = ("8.0", "8.1", "8.2", "8.3", "8.4", "8.5")
REQUIRED = {
    "checks / CodeQL",
    *(f"checks / PHP {v} {what}" for v in PHP for what in ("syntax", "unit tests")),
    "checks / PHPCS (WordPress Coding Standards)",
    "checks / PHPStan",
    "checks / Psalm taint analysis",
    "checks / Required plugins (from the organisation)",
    "checks / Review rules (wordpress-plugin)",
    "checks / Translations complete (languages/*.po)",
    "checks / WordPress Plugin Check",
    "checks / i18n (wp i18n make-pot)",
    "checks / readme.txt and versions",
    "tests / Integration (single site)",
    "tests / Integration (network)",
    "tests / E2E (single)",
    "tests / E2E (network)",
}


def test_c1_the_entry_above_diluxone_users_wordpress_requires_the_26():
    listed = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"]
    names = list(listed)
    entry = listed[names[names.index("diluxone-users-wordpress") - 1]]
    checks = entry.get("required-checks") or []
    assert len(REQUIRED) == 26
    assert len(checks) == 26, "not 26 names"
    assert set(checks) == REQUIRED
    assert not {"tests / Integration tests (wp-env)", "tests / E2E (Playwright)"} & set(checks)
    assert [k["kind"] for k in entry["kinds"]] == ["wordpress-plugin"]
