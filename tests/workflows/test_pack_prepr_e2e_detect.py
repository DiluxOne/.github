"""#1224: the wordpress-plugin pack's pre-pr leaves E2E to the pull request
when its specs call `wp-env run` from the checkout (#1203), wherever under
tests/ they live (tests/E2E/ too, as the pack's own test map knows), and
runs them as before when none does."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("pack_prepr_isolated_1224", Path(__file__).with_name("test_pack_prepr_isolated.py"))
_harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_harness)

pytestmark = _harness.pytestmark
make_pre_pr = _harness.make_pre_pr

NOTICE = "E2E left to the pull request"


def e2e_ran(ran):
    return [r for r in ran if r["cmd"] == "e2e-run.sh"]


def test_c1_capitalised_e2e_dir_with_wp_env_run_is_left_to_the_pr(tmp_path):
    # The specs live under tests/E2E/ and their helper runs `npx wp-env run`
    # from the checkout, which reaches the maintainer's own environment.
    files = {
        "tests/E2E/specs/settings.spec.ts": "import { home } from '../helpers/site';\ntest('home', () => home());\n",
        "tests/E2E/helpers/site.ts": "export const home = () => execSync('npx wp-env run cli wp option get home');\n",
    }
    done, ran, work = make_pre_pr(tmp_path, files=files)
    assert done.returncode == 0, done.stdout + done.stderr
    assert e2e_ran(ran) == [], ran
    assert NOTICE in done.stderr, done.stderr

