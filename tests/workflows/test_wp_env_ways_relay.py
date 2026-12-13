"""#1123: every reproduction way of the wordpress-plugin pack that starts
wp-env carries the relay of #1047. The confined run has no network and no
Docker daemon, so a repository's Playwright global setup or teardown that
calls `npx wp-env run cli wp ...` (DiluxOne/diluxone-multisite-user-sync-wordpress#109,
the `browser` way) fails with ERR_SOCKET_CLOSED_BEFORE_CONNECTION and Test
first has no verdict. #1047 gave the relay to `browser-network` only."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PACK = yaml.safe_load((ROOT / "kinds/wordpress-plugin/pack.yml").read_text(encoding="utf-8"))


def starts_wp_env(way):
    return any("wp-env start" in str(step) for step in way.get("setup") or [])


def test_every_way_that_starts_wp_env_has_the_relay():
    ways = PACK["repro"]["ways"]
    missing = [name for name, way in ways.items() if starts_wp_env(way) and not way.get("relay")]
    assert missing == [], f"ways that start wp-env with no relay: {missing}"


def test_the_browser_way_relays_as_the_network_way():
    ways = PACK["repro"]["ways"]
    assert ways["browser"].get("relay") == ways["browser-network"]["relay"], ways["browser"].get("relay")


def test_the_lane_takes_the_browser_ways_spec_with_its_relay():
    """The bugfix-reproduced lane seals the way's JSON in the PRD
    (scripts/repro-lane.py way_spec): a browser bug's way, now with its
    relay, is still a way the lane takes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("repro_lane", ROOT / "scripts/repro-lane.py")
    lane = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lane)
    way = dict(PACK["repro"]["ways"]["browser"])
    sealed = {k: way[k] for k in ("setup", "run", "junit", "teardown", "minutes", "relay")}
    sealed["test"] = "tests/e2e/repro/issue-7.spec.ts"
    try:
        got = lane.way_spec(sealed, 7)
    except ValueError as e:
        got = str(e)
    assert got == sealed, got
    bad = dict(sealed, relay={"bin": "x"})
    try:
        lane.way_spec(bad, 7)
        refused = False
    except ValueError:
        refused = True
    assert refused, "a relay that is not {bin, script} was taken"
