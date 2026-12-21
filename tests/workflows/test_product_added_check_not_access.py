"""#1391 C1: a product's pull request that adds a screen with a new
permission check is not Access. Access is told by what is lost (a check
removed, or loosened: its argument changed) and by what is granted (a
role, a capability), never by a check added (`when: lost` in
kinds/wordpress-plugin/surface.yml, scripts/surface.py)."""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1391_c1", "autonomy.py")
surface = load("surface_1391_c1", "surface.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-users-wordpress"
THERE = autonomy.merge(ORG, {}, PRODUCT)


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def sensitive(tmp_path, base, head):
    """surface.py --sensitive wordpress-plugin over a repository whose first
    commit holds BASE ({path: text or None}) and its second HEAD."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "commit.gpgsign", "false")
    for files in (base, head):
        for path, text in files.items():
            p = tmp_path / path
            if text is None:
                if p.exists():
                    p.unlink()
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x")
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "surface.py"), "--sensitive", "wordpress-plugin", "HEAD~1", "HEAD"],
                         cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode in (0, 1), run.stderr
    return [l for l in run.stdout.splitlines() if l.strip()]


MAIN = "<?php\nrequire __DIR__ . '/includes/menu.php';\n"
SCREEN = """<?php
function dx_users_screen() {
    if ( ! current_user_can( 'manage_options' ) ) {
        wp_die( 'no' );
    }
    echo 'users';
}
add_action( 'admin_menu', function () {
    add_menu_page( 'Users', 'Users', 'manage_options', 'dx-users', 'dx_users_screen' );
} );
"""
ROUTE = """<?php
register_rest_route( 'dx/v1', '/users', array(
    'callback'            => 'dx_users',
    'permission_callback' => function () { return current_user_can( 'list_users' ); },
) );
"""


def access(lines):
    return [l for l in lines if l.startswith(autonomy.ACCESS_PREFIX)]


def test_c1_a_new_screen_with_its_permission_check_is_not_access(tmp_path):
    lines = sensitive(tmp_path, {"plugin.php": MAIN}, {"plugin.php": MAIN, "includes/screen.php": SCREEN, "includes/route.php": ROUTE})
    assert access(lines) == [], lines
    assert [r for r in autonomy.person_reasons(THERE, ["includes/screen.php", "includes/route.php"], [], [], lines) if r[0] == "Access"] == []


def test_c1_a_check_added_to_an_existing_function_is_not_access(tmp_path):
    base = "<?php\nfunction a() { return 1; }\n"
    head = "<?php\nfunction a() {\n    if ( ! current_user_can( 'edit_posts' ) ) { return 0; }\n    return 1;\n}\n"
    assert access(sensitive(tmp_path, {"includes/a.php": base}, {"includes/a.php": head})) == []


def test_c1_a_check_removed_or_loosened_is_still_access(tmp_path):
    removed = sensitive(tmp_path / "r", {"includes/screen.php": SCREEN}, {"includes/screen.php": SCREEN.replace(
        "    if ( ! current_user_can( 'manage_options' ) ) {\n        wp_die( 'no' );\n    }\n", "")})
    assert access(removed) and "includes/screen.php" in access(removed)[0], removed
    loosened = sensitive(tmp_path / "l", {"includes/screen.php": SCREEN}, {"includes/screen.php": SCREEN.replace(
        "current_user_can( 'manage_options' )", "current_user_can( 'read' )")})
    assert access(loosened), loosened


def test_c1_a_check_moved_within_the_file_is_not_access(tmp_path):
    moved = SCREEN.replace("    echo 'users';\n", "") .replace("        wp_die( 'no' );\n    }\n", "        wp_die( 'no' );\n    }\n    echo 'users';\n")
    assert access(sensitive(tmp_path, {"includes/screen.php": SCREEN}, {"includes/screen.php": "<?php\n// screen\n" + moved[6:]})) == []


def test_c1_a_grant_is_still_access(tmp_path):
    for name, line in (("cap", "$role->add_cap( 'edit_dx' );"), ("role", "add_role( 'dx_editor', 'DX', array() );"),
                       ("nopriv", "add_action( 'wp_ajax_nopriv_dx_users', 'dx_users' );")):
        lines = sensitive(tmp_path / name, {"includes/a.php": "<?php\nfunction a() {}\n"}, {"includes/a.php": f"<?php\nfunction a() {{}}\n{line}\n"})
        assert access(lines), (name, lines)


OPEN_ROUTES = {
    "return_true": "    'permission_callback' => '__return_true',",
    "closure": "    'permission_callback' => function () { return true; },",
    "arrow": "    'permission_callback' => fn() => true,",
}


def test_c1_a_new_route_open_to_visitors_is_access(tmp_path):
    for name, line in OPEN_ROUTES.items():
        route = ROUTE.replace("    'permission_callback' => function () { return current_user_can( 'list_users' ); },", line)
        assert line in route
        lines = sensitive(tmp_path / name, {"plugin.php": MAIN}, {"plugin.php": MAIN, "includes/route.php": route})
        assert access(lines) and "includes/route.php" in access(lines)[0], (name, lines)
        assert [r for r in autonomy.person_reasons(THERE, ["includes/route.php"], [], [], lines) if r[0] == "Access"], name


def test_c1_the_pack_splits_checks_from_grants():
    pack = surface.load_pack("wordpress-plugin")
    by_id = {e["id"]: e for e in pack["sensitive"]}
    check = next((e for e in pack["sensitive"] if e.get("when") == "lost"), None)
    assert check is not None and check.get("access") is True, "no `when: lost` check entry"
    for name in ("current_user_can", "permission_callback", "map_meta_cap", "is_super_admin"):
        assert name in check["pattern"], name
    grants = [e for e in pack["sensitive"] if e.get("access") is True and e.get("when", "changed") == "changed" and "add_cap" in e["pattern"]]
    assert grants and "current_user_can" not in grants[0]["pattern"], by_id.keys()


def test_c1_surface_self_test_passes():
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "surface.py"), "--test"], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout[-2000:]
