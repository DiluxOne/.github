# Kinds of project

The organisation's workflows and scripts know nothing about WordPress, or
about any other stack. What is specific to a kind of project lives in a
**pack**, a directory here, as data: its review profile, its rules, its
settings, the list of workflows that make up its [battery](#the-battery). A repository says
which kind it is, once, in its `.github/review-policy.yml`:

```yaml
kind: wordpress-plugin
```

| Kind | Pack | For |
| --- | --- | --- |
| `wordpress-plugin` | [`wordpress-plugin/`](wordpress-plugin/) | a plugin published on wordpress.org |
| `ai-agent-plugin` | [`ai-agent-plugin/`](ai-agent-plugin/) | a plugin for coding agents (Claude Code, Codex, Copilot, Cursor, Gemini, OpenCode), published in the organisation's catalog, the one org.yml `catalogs` names (#552, #568) |
| `engine-test` | [`engine-test/`](engine-test/) | the organisation's test repository (org.yml `test-repo`, `<org>-test` by default, #563), where the release lane plays every scenario before `v7` moves; no product, nothing published from it |

## What a pack holds

```
kinds/<kind>/
  pack.yml            the manifest: name, aliases, workflows, adapters, settings
  rules.yml           what this kind's reviewers send back, as rules the engine checks
  review-profile.md   what the Claude review reads for this kind, on top of review-profiles/general.md
  surface.yml         its public surface, its documentation paths and its high-risk paths (optional; "Public surface" below)
  dependabot.yml      the .github/dependabot.yml of its repositories (optional; "Dependabot" below)
  images.yml          wordpress-plugin only: the Docker images its wp-env starts and its dx.mk runs, mirrored to the organisation's packages ("The images of wp-env" below)
  tools.yml           ai-agent-plugin only: the coding agents, their manifests and how each installs ("The tools of a plugin for coding agents" below)
  *.md                anything a repository of this kind needs to know (wordpress-plugin/suppressions.md)
```

`pack.yml`:

| Key | What |
| --- | --- |
| `name` | The kind's name for people. |
| `aliases` | Other names a caller's `profile:` may use for this kind (one line, `[a, b]`). `plugin-wp` is the wordpress-plugin kind's: the name of its profile before packs existed, still accepted. |
| `workflows` | The reusable workflows in `.github/workflows/` that make up the [battery](#the-battery). |
| `pre-pr` | What the repository's `make pre-pr` must run (#479, [`scripts/pre-pr.py`](../scripts/pre-pr.py)), one item per line: every check its pull request and its merge queue run, one after the other, stopping at the first failure, starting and stopping what it needs (a plugin's wp-env sites) and relying on nothing started before it. `make pre-pr` is the one check before a pull request in every repository, whatever its stack: `dx check` runs it before the local review, and so does the autopilot before it marks a pull request ready. A repository of no kind lists what its own covers in its `.github/review-policy.yml` (`pre-pr:`). The daily drift check lists a repository whose Makefile has no `pre-pr` target, unless `repos.yml` says it has none by design (`pre-pr: {NAME: false}`); with org.yml `pre-pr: required`, the conventions check fails its pull requests. |
| `pre-pr-make` | How the `make pre-pr` of the kind's repositories runs (#479, `scripts/pre-pr.py render`): `run`, bash lines from the checkout, run as one script that stops at the first failure, and `finally`, run after it either way (the wp-env sites it started). `scripts/sync-repos.py pre-pr` writes it into the repository's `dx.mk`, a managed file its Makefile includes (`include dx.mk`, last, so a bare `make` keeps running the repository's own first target), so the organisation owns `pre-pr` and the repository's own targets stay its own: it adds its own checks as prerequisites (`pre-pr: my-check`), never in `dx.mk`. A Makefile whose own `pre-pr` has a recipe is left as it is, and the pull request says to make it a prerequisite. `DX_CENTRAL` is the organisation's checkout (`dx check` sets it; the autopilot's `.dx-central` is the default). The daily drift check lists a repository whose `dx.mk` is missing or differs. Every `dx.mk` starts with the security gate's lines (#956, `security` below), a repository of no kind's too, which gets a `dx.mk` of those alone; a kind with no `pre-pr-make` adds nothing after them, and its repositories add their own checks as prerequisites. Around `npx wp-env start` the wordpress-plugin kind's runs `offline-setup.sh apply` before it and `block` after it (the start's afterStart keeps the network for WP-CLI; `block` runs from `build/pre-pr` against the pre-pr's sites, `DX_OFFLINE_DIR` naming the checkout's `build/dx-offline`), and `restore` after its wp-env is destroyed (#1147, #1211): its tests never reach the internet. Its wp-env is its own (#1203): a config in `build/pre-pr` (`scripts/pre-pr.py wp-env`, the checkout's `.wp-env.json` and override, its paths read from there; its lifecycle scripts run from there too, as wp-env runs them, so their `wp-env run` reaches the pre-pr's environment), so the environment the checkout's config runs (`make env`) is never touched, on ports of its own (`DX_PRE_PR_PORT` and the next, by default the first two free ones after every port the checkout's environment may hold: wp-env's 8888 and 8889, `WP_ENV_PORT`, `WP_ENV_TESTS_PORT` and the ports its config names, which the pre-pr's config drops), which `WP_BASE_URL` and `WP_NETWORK_URL` name, and destroyed and removed at the end (`wp-env destroy --force`). Its integration suite runs where CI's integration jobs run it, read from the checkout's caller of `plugin-tests-wp.yml` (`scripts/pre-pr.py integration-targets`, with the plan `scripts/test-targets.py` makes: `integration-targets`, or the network unless `multisite` is false): the single site first, then the tests site made a subdirectory network with the plugin network-activated (`network-setup.sh`). Before its wp-env config is written, the plugins the checkout's caller names in `requires-plugins-from` (`scripts/pre-pr.py required-plugins`) are checked out beside it, `../<repo>`, where a Pro plugin's own `.wp-env.json` points (#1506, `scripts/required-plugins.sh beside ..`, part of `needed-by: wp-env`): from the organisation `origin` names, else DiluxOne, with `GH_TOKEN` only when the environment has one (a private one fails, naming it), a folder already there kept as it is; "Test first" does the same for its ways, from the base's caller. Its E2E runs from the checkout, where Playwright's configuration is; when a spec under `tests/e2e/` or that configuration calls `wp-env run` itself, which would reach the checkout's own environment, E2E is left to the pull request, saying so (a repository that wants it locally names `e2e` in `pre-pr-own` and runs it itself). `steps` names the pack's steps a repository may run itself, each a list of texts that exactly one line of `run` holds: a repository that runs one with its own tools names it in its `.github/review-policy.yml` (`pre-pr-own: [lint, e2e]`), makes it a prerequisite of its own, and its `dx.mk` leaves those lines out (#1203); a name the pack does not have stops the render, and the drift check says so. `needed-by` names the setup and teardown only some steps need (#1226): each entry its `steps` and the texts of its lines in `run` and `finally`, each held by exactly one line; when every one of its steps is in `pre-pr-own`, the `dx.mk` leaves those lines out too, so a wordpress-plugin repository that names `integration` and `e2e` there starts no wp-env (no `npm ci`, `offline-setup.sh`, `wp-env start` or `destroy`). Every `dx.mk` exports `DX_TOOLS`, the folder where `make pre-pr` installs its tools (the git directory's `dx-tools`), for any target of the Makefile, the repository's own too. A tool a check downloads is installed at the one version of [`tools/versions.yml`](../tools/versions.yml) (#1068, [`scripts/tool.sh`](../scripts/tool.sh), its SHA-512 checked), the same one the shared workflows install: the wordpress-plugin kind's puts WP-CLI there in the git directory, first on PATH, and the drift check lists a Makefile that still sets an image of its own (`WP_CLI_IMAGE`, `scripts/pre-pr.py tool_drift`). `image`, when the pack names one, is the PHP image `composer`, `php` and `wp` run in (#1203, `scripts/pre-pr.py in_image`): each is a wrapper in `$DX_TOOLS/bin`, first on PATH, that runs it there through `$(DX_RUN)` (`docker run --rm -i`), as the person's user, with the checkout, `DX_TOOLS`, the organisation's checkout and `TMPDIR` mounted where they are, so none of them runs on the host; `DX_PHP_IMAGE` and `DX_RUN` are dx.mk's variables a person may set. |
| `pre-pr-tools` | The commands the kind's `pre-pr-make` runs that a bare runner may not have, and the apt package of each (#682, `scripts/pre-pr.py tools`): each a block map, `command:` and `package:` (`- command: msgcat` and `package: gettext` under it; the PHP reader takes no flow maps), `[]` for none. The autopilot's `work` job (before the agent, so its own `check` runs on them) and its `verify` job (before `make pre-pr` in full) install the packages of the commands not on the runner's PATH, with `sudo apt-get install` when sudo is there; an install that fails fails the job, and `verify` then reads as `lost`, not as the agent's failure. A command `make pre-pr` still does not find makes its failure an engine failure, which starts no fix round: a maintainer adds it here (or to the runner's image) and continues the issue. |
| `runner-room` | What a GitHub-hosted runner carries that the kind's checks never use (absolute paths, a glob allowed): the autopilot's work and verify jobs remove it, with the cached Docker images, before `make pre-pr` ([`scripts/runner-room.sh`](../scripts/runner-room.sh), #1138). It is read as the engine reads YAML on the runners (yq, PyYAML where there is no yq); a list that cannot be read removes nothing, with a warning, and never fails the job (#1140). Left out, nothing is removed. |
| `unit` | The kind's unit suite, declared once (#1069, [`scripts/unit-suite.py`](../scripts/unit-suite.py), its one reader): `prepare`, a list of `{when, run}` run on the runner in the tree the tests read, before any test, when a file matches `when` (a glob; `run` one argument per item, `{central}` the organisation's checkout); `tools`, the commands `prepare` needs and their apt package (the `pre-pr-tools` form); `command`, one argument per item; and `suite`, what it runs. The shared unit job (`plugin-checks-wp.yml`), `make pre-pr` (`pre-pr-make` runs `unit-suite.py run`), the "Test first" check and the reproduction sandbox ([`scripts/repro-sandbox.sh`](../scripts/repro-sandbox.sh)) all run it, so a test passes or fails the same in all four. Read from the pack only: a repository's policy (`kind-settings` too) cannot add to it, and the kind it names only selects a pack. A kind with none runs `php vendor/bin/phpunit --no-coverage --do-not-cache-result tests/Unit` with nothing prepared. Where the tree's installed PHPUnit (`vendor/composer/installed.json`, else `composer.lock`) is 13 or later, `--do-not-cache-result`, which it deprecates, is dropped from the command (#1110); on 10 or later it carries `--cache-directory build/.phpunit.cache`, since Test first's sandbox leaves only `build/` writable and PHPUnit stops when it cannot create its cache (#1116); 9 or older, or unknown, run it as declared. wordpress-plugin compiles its `languages/*.po` (`scripts/plugin-i18n.sh compile`, which refuses a symlinked `languages/`, `.po` or `.mo`), with `msgfmt` from `gettext`. |
| `security` | What the kind adds to the security gate (#956, [`scripts/security-gate.py`](../scripts/security-gate.py)), which every repository's `make pre-pr` (the first lines of every `dx.mk`, a repository of no kind's too) and pull request ("security-gate / Security gate") run whatever its kind: `rules`, Semgrep rule files or directories of the repository's own, beside the organisation's in `policy/security-gate.yml`; `exclude`, globs of paths it never reads. `[]` for none. The kind's own checks stay as they are. Its suppressions are entries of the same `.github/review-suppressions.yml` with `rule:` in place of `sniff:` ([the suppressions file](#the-suppressions-file)). |
| `docs-map` | The docs the security gate's documentation check (#957, [`scripts/docs-check.py`](../scripts/docs-check.py)) asks a change to update with a path of the kind's repositories: a list of `{paths: [glob], docs: [path or glob]}`. An entry fails (`docs/map`) when the change touches one of its `paths` and none of its `docs`, unless the description's What changes has a line `Docs: none, <why>`. A repository adds its own entries under the same key in `.github/review-policy.yml`; both are read at the merge base, so a pull request cannot drop its own. `[]` (or no key) for none. |
| `instructions` | Which files of the kind's repositories an agent follows (#2039, read by [`scripts/openspec.py`](../scripts/openspec.py)), as globs, beside the organisation's in [`policy/behaviour.yml`](../policy/behaviour.yml): for ai-agent-plugin its skills, agents, commands and rules. A change to one is a change of behaviour, never of documentation, so the conventions check asks for the requirement of `openspec/` that describes it ([the rule](../rules/behaviour-description.md)). `[]` (or no key) for none of its own. |
| `own-checks` | What a repository of this kind requires of its own jobs in its **own checks** ruleset: `callers-of` (it needs one when it calls one of these workflows), `jobs` (the caller's job names whose checks are required), `skip` (check names left out). `scripts/sync-repos.py own-checks` creates it, and drops from it the matrix's `PHP X.Y syntax` and `PHP X.Y unit tests` below `settings.php.minimum` once the floor rises, which no longer run (#1118); it adds to it, created or existing, in the one PUT that only adds, the integration checks the repository's caller of `plugin-tests-wp.yml` runs (#1517, `scripts/pre-pr.py integration_checks`, named by the plan `scripts/test-targets.py` makes: `tests / Integration (single site)` and `tests / Integration (network)` where it declares one, the legacy `tests / Integration tests (wp-env)` when it leaves `integration-targets` out, none when `integration` is false), so a criterion an integration test proves meets G7, and the daily drift check lists one that lacks them. A repository whose repos.yml entry names `required-checks` (#842, DiluxOne/.github) gets exactly those instead. |
| `detect` | How detection recognises a repository of this kind (#191, `scripts/detect.py`): `files` that must be at its root, a `header` (a root file matching `glob` whose first lines match `pattern`), `any-files` (paths from its root, in a folder or not, one of which must exist: ai-agent-plugin's manifests), and the `roles` a proposal gives its paths. Detection only proposes: the daily run opens an issue and a pull request adding a new repository to `repos.yml`, and a person merges it. |
| `battery-needs` | The files the battery needs at a repository's root beside what `detect` asks for (#681), one line (`[composer.json]` for wordpress-plugin, whose checks run composer's scripts). A kind that has it opts in: `scripts/sync-repos.py callers` (and the daily drift check) writes no caller of the battery, but those every repository has, to a repository whose root does not meet `detect` (`detect.matches()`) or lacks one of these files, and says what it lacks; a caller it already has is never removed. A kind without it gets its battery's callers whatever its root holds. |
| `adapters` | The engines the kind's checks run and the language adapter each reads with. |
| `settings` | What the workflows read from the pack, free-form per kind (for wordpress-plugin, `php`: `tools`, the PHP every tool runs on, `minimum`, the oldest every plugin supports, and `analysis-only`, the dev packages the unit tests leave out, read by [`scripts/php-versions.py`](../scripts/php-versions.py); `plugin-check`: `strict`, `categories`, `include-experimental`, `ignore-codes`). |
| `autopilot` | What the autopilot adds to every change of this kind beside what the Spec names (#341), one instruction per line, read into its work prompt by [`scripts/autopilot.py`](../scripts/autopilot.py) for the kind the repository's `.github/review-policy.yml` declares. For wordpress-plugin, the change's changelog line in a file of its own, `changelog.d/<the issue's number>.md`, never in `readme.txt`, which the release writes (#452); before the plugin's first version, in `readme.txt`'s newest entry (#1150), and the translations in their normalised form (`languages/*.pot` and `*.po`, every new string translated, never a `.mo`). |
| `repro` | How a bug is reproduced, by the layer the triage says it shows in (#352), on the issue's board (#801), read by [`scripts/repro-ways.py`](../scripts/repro-ways.py), whose header says what each key means. `ways`: one per way, each for a `layer` (`logic`, `browser`, `cli`, `api` or `workflow`, a CI workflow's wiring, or a list of them; a repository's own way comes first), with the `test` file the agent writes (`{n}` the issue's number) and the `needs` it must find; `sandbox: php-unit` runs it in [`scripts/repro-sandbox.sh`](../scripts/repro-sandbox.sh), and any other is a command way: `setup` (with the network, before the test is in the tree), `theme` (installs a theme a report names), `run` and the `junit` report it writes (`case`, what the report names the test by when no test case carries its file, and `assertion`, what a failure that is an assertion's says, for a framework the verdict does not know), run by [`scripts/repro-run.sh`](../scripts/repro-run.sh) with no environment and no network but the machine's; `minutes`, and `context`, `list`, `example` and `guide` for the writer's brief; `lint` (#1974), for either kind of way, a command with `{test}` that checks the written test against the repository's own rules, once, before the test is run or sealed: exit 0 accepts it, exit 1 refuses it with the command's output, which the writer gets for its one retry (the same one a test that did not run has), and any other exit, or more than 120 seconds, is a lint that could not run, a warning in the log (`lint command could not run: <reason>`) after which the test is judged as without one, so a tool that refuses with another code is wrapped; it is read from the default branch, runs from the repository's root on a plain checkout (with Composer's tools when there is a `composer.json`), before `setup`, with no environment but `PATH`, `CI` and an empty `HOME` and with no shell (its words are split as a shell splits them; `&&`, a pipe or a variable goes in a script it names), must only read the test, which is untrusted, never execute it, and is no part of what a lane issue seals; `runs-step` (#841), true when the way's test must run a step: one that does not run the step's command (its `run:`, or a script a workflow calls) through a process call is broken, whatever its report says; `fixed` (#707), a test no model writes, copied to `test` in place of the writer's (`{kind}` the pack's folder; `{n}` and `{scenario}`, the issue's `dx-scenario` mark, filled), a command way's; `relay` (#1047), `{bin, script}`, for a command way whose run calls a tool that needs the runner's Docker daemon: `script` (`{kind}` the pack's folder) is started as the runner's user before the run, on a socket only the runner and the confined user open, and a shim in the place of `bin` hands it each call, of which it runs only `run <cli|tests-cli> <command...>`, inside wp-env's containers, with no token, for the way's remaining minutes; it runs a copy of `bin`'s package and every package it loads, made before the test is in place in a folder of the runner's alone outside the checkout (wp-env's containers can write the checkout as the runner), and refuses a call once wp-env's configuration changed; `bin` is a link to that copy, and the checkout's `.npmrc`, `package.json` and `.wp-env*.json` are put back as they were before the test, before the teardown (which is not run when they cannot be), which runs as that copy's `stop` with a PATH that holds nothing of the checkout, never through `npx` from it; its run that writes no report is no verdict (`limit`), where any other way's is broken. `affected`: paths mapped to the tests a pull request that touches them runs instead of the whole suite, when every path it touches is mapped (an entry with no tests names what no test covers, such as wordpress-plugin's `readme.txt`); a test may follow a convention (#1146): `{path}`, the changed file itself, or a glob with `{stem}`, the specs named after the changed file (`includes/class-account-closing.php` and `src/AccountClosing.php` give `account-closing`), which covers a path only when it names a spec there; wordpress-plugin's pack maps a plugin that way, with nothing of its own. `smoke` (#479): the few specs a pull request and the merge queue's group run beside the mapped ones (`scripts/e2e-run.sh`, `LEVEL=pr` and `queue`); the pack's, then the repository's. The whole regression runs on the release, the change that moves the kind's `settings.release-marker` (wordpress-plugin's `Stable tag:` line), and on the nightly run ([`scripts/test-level.py`](../scripts/test-level.py)); a kind with no marker has its whole regression on its nightly run. A repository changes a way, adds one or switches one off (`false`) in its `.github/review-policy.yml`, and adds its own `affected` and `smoke`; the organisation's `repos.yml` may hold one for it too (`repro:`, under its name), read between the pack's and its own (the installer proposes one there from the repository's stack, [`policy/repro-stacks.yml`](../policy/repro-stacks.yml), the stacks every kind shares, for a repository that declares none, #377). Nothing falls back to a stack (#376): a layer with no way, or a way whose `needs` are missing, gets `needs-human`, its board says `no-way` with the reason, and its comment says how to declare one, before any model runs; a repository that declares no way at all (no kind, nothing in `repos.yml` `repro:` and nothing in its policy) has none, and the daily drift check lists it unless `repos.yml` says it has none by design (`repro: {<name>: false}`). DiluxOne/.github, which has no kind, declares its own in its `.github/review-policy.yml`: `python` (a pytest test under `tests/repro/` that calls the script the report names) and `workflow` (one that runs a workflow's step with stubs on PATH and asserts on what it did; with `runs-step: true`, a test that does not run the step's command is no verdict, "the test runs no step", #841), both with `lint: python3 scripts/literal-slices.py {test}` (#1974), the rule the scripts job holds every test here to. For wordpress-plugin, `unit` (PHPUnit under `tests/Unit/Repro/`, for logic, WP-CLI and REST bugs) and `integration` (#1517, declared after `unit`, so a reproduction still writes a unit test: PHPUnit under `tests/Integration/`, on wp-env's tests site after the browser way's setup, the command of the "Integration (single site)" job of plugin-tests-wp.yml limited to the one test and writing JUnit, through the same `relay`, for the "Test first" check's integration tests) and `browser` (Playwright on wp-env under `tests/e2e/repro/`, through [`playwright.dx-repro.config.ts`](wordpress-plugin/playwright.dx-repro.config.ts)), then `browser-network` (#1032), declared after it so a reproduction keeps the single site: the same setup, then the tests site turned into a subdirectory network with the plugins of the checkout's `requires-plugins-from` network-activated first, in the order declared (one that cannot be fails the setup, naming it, #1846), then the plugin ([`network-setup.sh`](wordpress-plugin/network-setup.sh), what the "E2E (network)" job of plugin-tests-wp.yml does), and the run through the repository's `playwright.network.config.ts` ([`playwright.dx-repro-network.config.ts`](wordpress-plugin/playwright.dx-repro-network.config.ts), which keeps the repository's projects by their role, #1038: its spec project as `chromium`, with its `use`, `dependencies` and `testDir`, and the projects it depends on and their teardowns by their own names), for the "Test first" check's network specs; its `relay` ([`wp-env-relay.py`](wordpress-plugin/wp-env-relay.py), #1047) runs the `npx wp-env run tests-cli` calls of the repository's own network setup and teardown projects, which the confined run cannot make itself; `browser` has the same relay (#1123), for a repository's Playwright global setup and teardown that call `npx wp-env run cli`. For ai-agent-plugin (#653), `unit`: pytest, with PyYAML, under `tests/repro/`, for logic and command bugs; a repository of the kind with no Python tests switches it off (`repro: {ways: {unit: false}}`) and declares its own. For engine-test (#707), `fixed`, for every layer: [`repro-fixed.py`](engine-test/repro-fixed.py), which fails while `scenarios/<scenario>/greeting.md` says "helo" (what the release scenario `bug-reproduced` lands on main first) and passes otherwise (`bug-not-reproduced` and `bug-by-person-merges` have no greeting: each lands a file of its own that shows no bug, #764, a notice and a footer, a defect no other bug body describes, #881, #916), so the test repository's bugs are reproduced with no model. |
| `test-first` | Where the kind's tests are, for the "Test first" check (#734, [`scripts/test-first.py`](../scripts/test-first.py), [docs/testing-and-quality.md](../docs/testing-and-quality.md)), which enforces [test first](../rules/test-first.md) and which the review checks too: `tests`, a list of `{paths: [globs], way: <name>}` (and `check:`, #842, the required check that runs them, which gate G7 waits on: a name, or a list of alternatives, #1545, each a name or a glob where `*` is any run of characters but `/`, the first that names a required check of the repository giving every required check it matches, all of which must pass, as wordpress-plugin's `["checks / Unit tests", "checks / PHP * unit tests"]` and `["tests / E2E (Playwright)", "tests / E2E (*)"]`; none: "test-first / Test first", for a `fix` or `feat`, which is also the proof of their tests when the repository requires no check the entry names, #1899; #1391: every plugin pack names one, so a `test` pull request meets G7 too, and `sync-repos.py own-checks` reports one that is not a required check of the repository under any of its names; and `skipped:`, #1966, `{target, setup}`: the integration target, one of the repository's own at the base, where a file runs once more when some of its cases were skipped, and the commands that make it after the way's `setup`, the file being judged from both runs, which keep to the way's `minutes` together, #1965), a file under `paths` being a test run by the reproduction way `way` of the same declaration's `repro:` (its sandbox, or its `setup`, `run`, `junit`, `assertion`, `teardown`, `minutes` and `relay`), so a kind says how it runs a test in one place; `not-tests`, globs that are never a test (release scenarios, fixtures, expected outputs); `setup`, commands that install the dev tools, with the network, on the base's checkout (never the head's manifests, whose install scripts would run unconfined beside the verdict), before any test is in place; `jobs` (#1349), the most parallel jobs the tests are spread over (an integer from 1 to 20, 1 when left out: there is no limit on how many tests, and the plan cuts them in as many jobs as their ways' minutes need, up to it; wordpress-plugin 6, the others 3). A `fix` or `feat` pull request must add or change a test that fails at the base and passes at the head. Read from the base commit; repos.yml (under the repository's name) and the repository's own policy add `tests` and `not-tests` and replace `setup`. Every pack declares one: wordpress-plugin `tests/Unit/**/*Test.php` by `unit`, `tests/Integration/**/*Test.php` by `integration` (#1517, its `check:` "tests / Integration (single site)", which `sync-repos.py own-checks` requires with the network job's; its `skipped:` a network, made by `network-setup.sh`, #1966), `tests/e2e/network/**/*.spec.ts` by `browser-network` (on a subdirectory network, #1032; listed first, as the first entry that matches gives the way), every `tests/e2e/single/**/*.spec.ts` by `browser-single` (on a single site even when the repository's `.wp-env.json` says `"multisite": true`: `single-site-setup.sh` sets it to false in `.wp-env.override.json`, keeping its own keys, #1132) and every other `tests/e2e/**/*.spec.ts` by `browser`, each also under `tests/E2E/` (#1545), with `composer install` as setup; ai-agent-plugin `tests/**/test_*.py` by `unit`; engine-test `tests/repro/test_*.py` by `fixed`, `scenarios/**` never a test. A repository that declares none fails its `fix` and `feat` pull requests, told how to declare one, and the daily drift check lists it. |
| `identity`, `fixed-change`, `core`, `callers`, `cleanup`, `publishes` | engine-test only (#563, read by [`scripts/org.py`](../scripts/org.py) `test_pack`): `identity`, the test identity (`secret`, its token's secret in the `release` environment, and `login`, `{org}` the organisation's login lowercased), which may accept in a repository of this kind and nowhere else; `autopilot: fixed-change` with `fixed-change.file`, the change the autopilot commits per criterion instead of calling a model (`autopilot.py fixed`: autopilot.yml skips the model's steps there), its review too (#943: on a release scenario's pull request whose scenario has no `review: model` in tests/release/scenarios.yml, claude-review.yml writes a fixed answer, `scripts/fixed-review.py`, risk at the policy floor and not blocking, with no model; the scenarios that test the review keep the model's), and its triage (#946: an issue a release scenario opened is triaged with no model, `scripts/fixed-triage.py`, a `fix` title an unconfirmed bug of the logic layer, anything else an enhancement; a scenario with `triage: model` keeps the model's), and `fixed-change.ask`, a phrase on which its Spec stops, as a model asking would, until someone who decides answers in a comment (#696: `autopilot.py fixed_asks`, so a stop and its answer are played whole); `core`, the test repository's own core globs in place of org.yml `core` (`org.py core_of`), the directory of the scenario of one change to the core at a time alone (`scenarios/core-one-at-a-time/**`, with `fixed-change.file` `scenarios/{scenario}/{n}.test.md`, named `*.test.*` so that G6 counts it as the test of its criterion and the pull request of a Normal Bug merges by policy (#835), met by being written and changed by the pull request with no required check asked of it, since none runs it (#860: `autopilot.py check_evidence` passes the pattern to G7 in the test repository alone), `{scenario}` the issue's `dx-scenario` mark; #709), so only that scenario's two issues touch the core and wait on each other, and every other scenario's Spec touches none and plays at once (`release-scenarios.py core_problems` fails for any other scenario that writes under it); `callers`, the shipped callers (workflow-templates/) the installer writes there, and `sync-repos.py callers` too (#748: one that no other repository has, `test-pull-request.yml`, the pull-request pipeline in place of the required workflow, it writes to this kind's repository alone and holds job for job there, and compares with nothing elsewhere), the only ones the scenarios play (`release-scenarios.py coverage`; every other is held by `caller-contract.py check`); `cleanup: after-run`, its issues and pull requests closed and their branches deleted after each run, and the issues the engine opened from them (the reproduced bug's), with their pull requests (#985); `publishes: never`, no release and no catalog. The daily drift check fails when a repository of this kind is also of a product kind or in a catalog, or when the identity can accept elsewhere. |
| `readme-block` | A file of the pack (`readme-block.md` for wordpress-plugin, #1128) that `scripts/sync-repos.py files` keeps at the end of a public repository's `README.md` (its visibility read from GitHub, never a list), between `<!-- dx:dev-build:start -->` and `<!-- dx:dev-build:end -->` markers, as it keeps the `dx:org` block in `AGENTS.md`: replaced between them, never a `README.md` created, a broken pair of markers refused. The wordpress-plugin pack's says where the plugin's development build is (Releases, tag `dev`) and how to install it ([docs/plugin-releases.md](../docs/plugin-releases.md)). A kind without it gets no README block. |
| `distignore` | A file of the pack (`distignore` for wordpress-plugin, #1288): the default `.distignore`, what the release zip leaves out (dx.mk, the tests, the CI and tool configuration). `scripts/sync-repos.py pre-pr` writes it into a repository that has none, in its make pre-pr pull request (`scripts/pre-pr.py` `wanted`), and adds only the missing `dx.mk` line to one the repository has, its own lines kept (#1255); the kind's `make pre-pr` fails a plugin without one, naming the `cp` that adds the default. A kind without it gets none. |
| `release` | How a version of this kind is released (#82), read by [`scripts/release-issue.py`](../scripts/release-issue.py): `publishes-to` (where it goes, for people; `{catalog}` is the organisation's catalog for the kind, org.yml `catalogs`, so the pack names no organisation's own, #568), `workflow` (the reusable workflow that releases it, ending at the GitHub release with its build, #287; the repository's caller of it holds the inputs), `publish` (the reusable workflow that, on that release's publishing, sends its build where the kind publishes; for wordpress-plugin, `plugin-publish-wp.yml` to wordpress.org), `prepare` (the command that turns the default branch into the release pull request, one argument per item: `{version}`, `{central}` for the checkout of this repository, any other `{name}` the caller's input) `defaults` (an input the caller leaves out) and `stable` (where the version in production is published, `url` with `{slug}` and the JSON `field`, which [`scripts/production-version.py`](../scripts/production-version.py) checks the last GitHub release against before a security patch, #247) and `tried-on` (#1128: `true` for wordpress-plugin, whose release notes quote the Release form's optional "Tried on (WordPress plugins)", the site and the `X.Y.Z-dev.N` the maintainer tried, through `release-issue.py tried-on`; it never holds a release, and a kind without it ignores the field). A kind without it publishes nothing, and its release issue says so. |

A repository can add to a list in `settings` from its own policy, never
replace a value: it adds an exception, it does not turn a gate off (nor
choose its own PHP: `php.tools` and `php.minimum` are the pack's alone, nor
its WordPress, `wordpress.core`, though a plugin that pins `core` in its
`.wp-env.json` keeps it, #1148). The
checks read that policy from the base branch, so a pull request cannot
exempt itself; its additions apply once it has merged.

```yaml
# .github/review-policy.yml
kind: wordpress-plugin
kind-settings:
  plugin-check:
    ignore-codes: [some_code_this_plugin_cannot_avoid]   # added to the pack's list
```

## The battery

A kind's **battery** is the set of reusable workflows in `.github/workflows/` that check, test, release and publish a repository of that kind, as its pack lists them under the `workflows` key of `pack.yml`: for wordpress-plugin, `plugin-checks-wp.yml`, `plugin-tests-wp.yml`, `plugin-release-wp.yml` and `plugin-publish-wp.yml`. It is not what every repository gets whatever its kind (the `every-repository` workflows of [`repos.yml`](../repos.yml), `issues.yml`, `issues-fork.yml` and `pull-request-comments.yml`, and `org-pull-request.yml`, which the organisation's ruleset requires): only a repository of that kind gets its battery. A repository runs it through its callers, the files from [`workflow-templates/`](../workflow-templates/) that `scripts/sync-repos.py callers` writes into its own `.github/workflows/` and that name the battery's workflows, since GitHub cannot pick a reusable workflow from data ("How the pieces find the pack" below).

## The images of wp-env

A wordpress-plugin's CI never pulls the Docker images its wp-env starts from Docker Hub, whose anonymous pulls are rate-limited per IP, which GitHub's runners share (#1277). [`wordpress-plugin/images.yml`](wordpress-plugin/images.yml) lists them as Docker Hub references (`mariadb:lts`, `wordpress:php{php}`, `wordpress:cli-php{php}`, `{php}` the site's PHP, and `composer:2`, the image dx.mk runs composer, php and wp in, #1287) and names the mirror, `ghcr.io/diluxone`. [`image-mirror.yml`](../.github/workflows/image-mirror.yml), every day and on a change to the list, copies each to the mirror under the same name and tag, one per PHP of the pack (`php.tools` and `php.minimum`), and fails naming any it could not copy ([`wordpress-plugin/images.sh`](wordpress-plugin/images.sh) `mirror`). Before `npx wp-env start`, `offline-setup.sh apply` in the suites of `plugin-tests-wp.yml` (whose step sets `DX_IMAGES_PULL=true`; nothing else does, not `GITHUB_ACTIONS`, which every test inherits on the runner) pulls the ones the site runs (its PHP is `WP_ENV_PHP_VERSION`, else the `phpVersion` of the checkout's `.wp-env.override.json` or `.wp-env.json`) from the mirror and tags them under their Docker Hub names (`images.sh pull`), so wp-env finds them locally and pulls nothing; one the mirror lacks is pulled by wp-env from Docker Hub as before, with a warning that names it, and the step never fails for it. The autopilot's `work` and `verify` jobs (before the agent and `make pre-pr`) and `scripts/repro-run.sh` (before a Test first way's setup; `DX_IMAGES_PULL`, true when unset there, set to anything else turns it off) pull them the same way (#1287). An image wp-env or dx.mk adds is one more line in the list.

## How the pieces find the pack

- [`scripts/policy.py`](../scripts/policy.py) reads `kind:` and fails on a
  kind that has no pack. Every mode writes `kind`; `POLICY_MODE=kind` writes
  the kind, the paths of its rules and profile, and its settings merged with
  the repository's `kind-settings` (as JSON, which a workflow reads with
  `fromJSON`). `policy.py --profile <name>` resolves a `profile:` (general, a
  kind, an alias).
- [`scripts/kind.sh`](../scripts/kind.sh) is that call from a workflow: the
  policy from the base branch, the workflow's own kind as the default.
- The Claude review ([`claude-review.yml`](../.github/workflows/claude-review.yml),
  [`review-reply.yml`](../.github/workflows/review-reply.yml),
  [`scripts/review-brief.sh`](../scripts/review-brief.sh),
  [`scripts/local-review.sh`](../scripts/local-review.sh)) adds the kind's
  `review-profile.md` to `general.md`: the one the caller's `profile:` names,
  or, when it names only `general` (the default now), the one of the kind the
  repository declares.
- The engine, [`scripts/review-rules.php`](../scripts/review-rules.php), runs
  `kinds/<kind>/rules.yml` (`--kind <kind>`).
- [`scripts/php-versions.py`](../scripts/php-versions.py) turns the pack's
  `php` and the plugin's own `Requires PHP` into the PHP the checks run on:
  the tools' PHP, the minimum they analyse for, and every release between
  the two for the syntax and unit-test jobs. A plugin that still declares a
  higher `Requires PHP` than the pack's minimum is checked from its own,
  with a warning, until it lowers it; one that declares a lower one is
  checked from its own too, with a notice, until its next major, which
  must declare at least the minimum (#1130); a pull request that raises it
  above both the base's and the minimum fails.
- What a screen looks like is not the kind's: it is the design system's
  ([`design-systems/`](../design-systems/)), which a repository names in
  `repos.yml` whatever its kind. Its pattern rules for CSS run in the
  kind's checks all the same (`plugin-checks-wp.yml`,
  `Design system (stylelint)`, [`scripts/design-lint.py`](../scripts/design-lint.py)):
  a rule about how a screen looks goes into the system's `rules.yml`, not
  into a pack's.

**What a pack cannot do: choose the workflows.** GitHub resolves a
`uses: owner/repo/.github/workflows/file.yml@ref` line before anything runs,
so a reusable workflow cannot be picked from data. The workflows of a kind
stay files in `.github/workflows/`, with the kind's suffix
(`plugin-checks-wp.yml`), and a repository's caller names them (the
templates in [`workflow-templates/`](../workflow-templates/) do). What those
files hold is the generic part: they take the kind as an input, read its
rules and settings from the pack, and run the generic engine. `pack.yml`
lists them so a person (and `policy.py --test`) can see the battery in one
place. A repository that declares another kind than the workflow it calls
fails the checks with that message.

## Adding a rule after a rejection

Every rejection becomes one entry in the kind's `rules.yml`, never a new
script or workflow. In the same pull request:

1. **Write the entry** (fields below): an `id` in kebab-case, the `type`
   that reads the shape, a `severity`, the `message` a contributor sees (what
   the reviewer objects to and what to do instead), and the `source`: which
   review and when, e.g. `wordpress.org plugin review, DiluxOne Users+ round 1
   (T10), 2026-10-01`.
2. **Write its fixtures**: under `fixtures.fail`, the shortest code that must
   trip it (the line the reviewer quoted, trimmed); under `fixtures.pass`, the
   closest code that must not (the fix, and the look-alikes that are fine). A
   rule without both does not load.
3. **Run** `php scripts/review-rules.php --test` (every fixture of every pack)
   and the rule on the repositories of that kind
   (`php scripts/review-rules.php --kind <kind> --repo <checkout> --tree <shipped tree>`):
   a finding there is either real (fix it, or list the exception) or the
   rule is too wide (narrow it, and add the case as a `pass` fixture).
4. **Teach the reviewer** too, when reading is needed beyond what the rule
   sees: a bullet in the kind's `review-profile.md`.

A shape no rule type can read is the one case for touching the engine: a
new rule type (or a new option of one) in `scripts/review-rules.php`, with
its own tests in `--test`, and the rule as data on top of it.

### Rule fields

Every rule: `id`, `type`, `severity` (`error` fails the check, `warning` and
`notice` annotate), `message` (with the `{placeholders}` of its type),
`source`, `fixtures` (`fail` and `pass` lists; an item is the code of one
file, or a map of path to content for several), and optionally `scope`
(`tree`, the code that ships, the default; or `repo`, the repository root),
`language` (the adapter; the file's `language:` by default) and `flags`
(regular-expression flags, e.g. `i`, `s`).

Regular expressions are PCRE, written as the body only (no delimiters);
single-quoted YAML keeps backslashes as they are (`'\$_GET'`).

| Type | Reads | Fields | Placeholders |
| --- | --- | --- | --- |
| `comment` | every comment | `pattern`; `unless` (a comment that also matches it is fine) | `{match}` |
| `call-arg` | an argument of a function call, written as `fn()`, `\fn()` or `Ns\fn()` | `functions` (a list, or a map of function to argument position; `"*"` is every call, methods included), `argument` (1-based position, or `any`), `argument-name` (the named-argument form), `except-functions`, `superglobals`, `when`: `present`, `below: N` (a value that is not a number literal counts as below), `contains-superglobal`, `is-superglobal`, `matches` | `{function}`, `{value}` |
| `forbidden-call` | a function call | `functions` | `{function}` |
| `hook-callback` | the function a hook is registered with (`'fn'`, `'Class::m'`, `array( $this, 'm' )`, `[ __CLASS__, 'm' ]`, `[ self::class, 'm' ]`, a closure, an arrow function, `$this->m( ... )`), resolved anywhere in the tree | `hooks` (globs over the hook's name; a part built at runtime reads as `*`), `registrars` (default `add_action`, `add_filter`), `public-hooks` (a callback also registered on one of these is skipped), `top-level-only` (a registration inside a function body is conditional, and skipped), `superglobals`, `ignore-keys` (a superglobal read whose literal key matches is not a read), `require`: a list of `calls: [...]` with `before-first: superglobal-read` and `when-no-read: pass`, or `contains: regex` with a `label`; either with `unless-calls: [...]` | `{hook}`, `{callback}`, `{missing}` |
| `forbidden-config` | configuration files in the repository (scope `repo`) | `files` (globs), `pattern` | `{match}` |
| `line` | each line of a text file (language `text` only) | `pattern`; `unless` (a line that also matches it is fine); `files` (globs; every file the adapter reads when none) | `{match}` |
| `suppression-allowlist` | every `phpcs:ignore` / `phpcs:disable` | `sniffs` (the checks whose suppression must be listed), `never` (checks that can never be listed), `file` (the list, default `.github/review-suppressions.yml`), `reason-pattern` with `reason-severity` and `reason-message` (a reason in the list that matches is reported), `stale-message` | `{sniff}`, `{fingerprint}`, `{entry}`, `{list}` |

A callback the tree does not define (a function of another plugin, a method
two classes share) is not read: the rule says nothing rather than guess.

### The suppressions file

A `suppression-allowlist` rule holds every suppression of the checks it
names to an entry in the repository's `.github/review-suppressions.yml`:

```yaml
suppressions:
  - file: includes/admin.php          # from the repository's root
    sniff: WordPress.Security.NonceVerification.Recommended   # as the comment names it
    fingerprint: c55a8742d2b6         # the code the comment covers
    reason: Which tab to draw; nothing is saved and nothing is printed from it.
```

The fingerprint is the first 12 hex digits of the SHA-1 of the code the
comment covers: the line it ends (a trailing `// phpcs:ignore`), or else the
next line with code, and the two lines with code after it, comments left out
and whitespace collapsed. Moving the block keeps it, changing that code does
not. Entries are matched one to one: two identical blocks in one file share a
fingerprint and need an entry each. An entry that matches nothing any more
(the code changed or went away) fails as stale, so the list never says more
than the code does. A `reason` that points somewhere else ("the caller
verifies it", "checked below") is a warning, as it is in the comment.
A bare `phpcs:ignore` (no check named) and the checks under `never` cannot be
listed at all. The security gate's entries (#956) share the file: `rule:` (the
gate's rule, as its report names it) in place of `sniff:`, the `fp` its
report shows as the fingerprint, and a `reason:`; the review rules leave
them to the gate, and one with no reason suppresses nothing. The file lives under `.github/`, so a pull request that adds
an entry is high risk and a person reads the reason.

To start one, or to see what is missing:

```bash
php scripts/review-rules.php --kind wordpress-plugin --repo . --tree build/<slug> --suggest-suppressions
```

It prints the missing entries with `reason: "TODO: …"`; each reason is
written by a person, for the reviewer who will read it.

## Public surface

An accepted Bug or Docs issue lets a `fix` or `docs` pull request through the
accepted-issue gate; it must not carry functionality nobody accepted in with
it (#144). The conventions check fails a pull request whose type is not
`feat` (and has no `!`), from an author who is not trusted (the policy's
`trusted-authors`, read from the base branch; bots are never checked), when
its diff adds what the kind's `surface.yml` lists. The message is neutral:
new functionality needs a Feature issue a maintainer accepted, with a link to
CONTRIBUTING.md. [`scripts/surface.py`](../scripts/surface.py) reads only git
objects (the diff, and the files at the merge base and at the head), so it
runs on a fork's pull request too, with no secret and nothing of the pull
request executed. A kind without `surface.yml` has no surface check.

`surface.yml`:

| Key | What |
| --- | --- |
| `docs-paths` | Shell `case` globs (`*` crosses directories) a `docs` pull request may change, added to the organisation's `docs-paths` in [`policy/review-policy.default.yml`](../policy/review-policy.default.yml) (all a repository without a kind gets). wordpress-plugin adds `readme.txt`. |
| `high-risk` | Globs (`**` crosses directories, `*` does not) that raise the review's floor to high, added to the organisation's `high-risk` and the repository's when [`scripts/policy.py`](../scripts/policy.py) computes it for a repository of the kind, as `repos.yml` gives it or its policy declares it (#764; each list only adds). engine-test adds `scenarios/high-risk-waits/**`, the directory of the release scenario that expects `risk:high` from its path (`release-scenarios.py coverage`, `risk_problems`). |
| `files`, `exclude` | Globs (`**` crosses directories, `*` does not) of the files the surface is read in, and of those never read (wordpress-plugin: dependencies at any depth; tests and hidden folders at the root only, so the same names deeper in cannot hide surface). |
| `surface` | The entries: `id`, `what` (how the message names it), `pattern` (a Python regular expression over a whole file, so a call may span lines), optionally `files` of its own, and `fixtures`. |
| `threats` | The kind's part of the threat trigger (#958, [`scripts/impact.py`](../scripts/impact.py) `threats`), added to the organisation's [`policy/threats.yml`](../policy/threats.yml) (add-only, as `high-risk` is): entries (`id`, `what`, `paths` globs and/or a `pattern` over one line, and `fixtures`, `fail` and `pass`, each a line or `{path: ...}`). When a Spec (its `Spec: files` paths and its lines) or a change (the paths it changes and the lines its diff adds or removes in code: a line of a docs path or a declared test, its `test-first:` read at the base, fires only an entry with `docs: true`) matches one, G3 needs its `Spec: threats` section whatever the issue's Type at the draft, and the review's brief says so; the auto-merge decision checks it again with the organisation's entries alone, on the paths the change touches and the Spec's text, not with the kind's entries nor the diff's lines. wordpress-plugin lists a request's input, permission checks, authentication and nonces; ai-agent-plugin its hooks, MCP servers and allowed tools (`docs: true`: a skill's Markdown is what the agent runs); engine-test none. `surface.py --test` runs their fixtures. |
| `sensitive` | Security-sensitive code (#287): entries (`id`, `what`, `pattern` over one line, `when`: `changed`, the default, for a line added or removed, `removed`, for what only weakens when it goes, such as an escape, counted per call so one moved to another line is not taken out, or `lost` (#1391), for a line of the base the head no longer holds as it was, so a permission check removed or loosened is found and one added is not; `access: true` for an entry about who can get in, which in a product asks for a test that an unauthorised user is refused; and `fixtures`). An autopilot's change that adds or removes a line one matches is merged by a person, whatever its issue's Type and the review's risk (`surface.py --sensitive`, read by the auto-merge decision; not knowing counts as touching, except for a kind with no list, which has nothing sensitive). wordpress-plugin lists permissions and capabilities, nonces, `$wpdb`, authentication, code that runs commands or writes files, and an escape or a sanitiser taken out. |

An entry whose `pattern` has a `name` group is new when that name (a quoted
literal compared without its quotes, or the expression as written,
whitespace aside) appears nowhere in the base's files of the entry: a hook
moved, or fired a second time, is not new. One without is new when the
changed files hold more matches at the head than at the base: a call changed
in place, or moved to another file, is not new (nor, by the same count, one
added where another is removed: the human merge reads that). The check is
required in every repository of the kind, so an entry stays conservative: a
pattern that is unsure says nothing, and the human merge still reads the
change.

Fixtures: `fail` (must be found) and `pass` (must not), each the head of one
new file (a string), `{base, head, path}` for one file, or `{files: {path:
{base, head}}}` for several (no `base`, the file is new; no `head`, deleted).
`python3 scripts/surface.py --test` runs every pack's.

## Dependabot

Every repository's `.github/dependabot.yml` comes from the organisation
(#178): `scripts/sync-repos.py dependabot` writes the kind's
`dependabot.yml` there, as a pull request with its issue, and the daily drift check
(`sync-repos.py check`) reports a repository whose file differs. A kind
without one, and a repository without a kind, get
[`policy/dependabot.default.yml`](../policy/dependabot.default.yml).

A template is a whole Dependabot configuration with one entry under
`updates` for every ecosystem the organisation's repositories use
(github-actions, npm, composer, docker), each with the comments right above
it and one `directories: ["/"]` line. A repository gets only the entries of
the ecosystems it has: github-actions always, npm with a `package.json` at
its root, composer with a `composer.json`, docker with a `Dockerfile`. A
kind's template may keep fewer: ai-agent-plugin's keeps github-actions
alone, since what a plugin bundles it pins on purpose (a plugin may test
three majors of a library side by side), so its repositories get their
actions' updates only, and `repos.yml` cannot add to an ecosystem the kind
does not keep. What
a repository adds lives in its entry of [`repos.yml`](../repos.yml) (`dependabot`), per
ecosystem, and nothing else is kept: `directories` (beside its root's; they
turn the ecosystem on) and `ignore` (Dependabot's own entries, written under
the entry). The rule a template keeps, and `sync-repos.py --test` holds it
to: every dependency on its latest version, so each ecosystem is checked
daily, with no cooldown and no `ignore`, its groups take every dependency
and every kind of update (majors included), one for the version updates and
one for the security updates, with the labels of
[`labels.yml`](../labels.yml) and a `ci` or `build` prefix with its scope
(`ci(deps): …`, `build(deps-dev): …`).

## The engine

[`scripts/review-rules.php`](../scripts/review-rules.php) is generic: rule
types and language adapters, no rule of its own. It reads the rules files
with a YAML subset parser of its own (no extension or library on a runner or
a laptop): block maps and lists, flow lists of scalars, quoted and plain
scalars, `|` and `>` blocks, comments. Anchors, tags, flow maps and multiple
documents are refused with their line, never guessed at; `--test` reads every
pack's files through it and through a real YAML library (yq or PyYAML, when
installed) and fails if the two differ.

A language adapter turns files into what the rule types ask for: comments,
calls and their arguments, function bodies, hook registrations,
suppressions. PHP's is `RR_Php_Adapter`, on PHP's own tokenizer, so a string
or a comment is never read as code. `text` (`RR_Text_Adapter`, #552) reads
what has no grammar here (shell, JSON, Markdown, TOML, YAML, scripts, files
with no extension) as lines, for the `line` rule type and `forbidden-config`;
the ai-agent-plugin kind's rules are written for it. Another language is a
class registered in `rr_adapter()`, with the rule types it reads in
`RR_LANGUAGE_TYPES` (a rules file that asks an adapter for another type does
not load); a rule names it with `language:`.

## The tools of a plugin for coding agents

A plugin of the `ai-agent-plugin` kind is wired into several coding agents,
each through a manifest of its own. [`ai-agent-plugin/tools.yml`](ai-agent-plugin/tools.yml)
says, for each tool, the manifest's path from the plugin's root and the
fields that hold its name, version and description, and how a person
installs it: `catalog` (a catalog file in the organisation's catalog, and the form
of an entry that points to the plugin's own repository; or `shares`, another
tool's catalog file that this tool reads too) or `instructions` (a command
from the plugin's repository, for its README). Each entry's `source` is the
documentation it was checked against; a tool whose documentation shows no
catalog a person can add from a GitHub repository stays `instructions`.
[`scripts/agent-manifests.py`](../scripts/agent-manifests.py) reads it and
knows no tool by name, so a new tool is one entry there.

## Adding a kind

A future `node-app`, say:

1. `kinds/node-app/pack.yml` (name, workflows, adapters, settings),
   `review-profile.md`, and `rules.yml` (it may start with no rules of
   substance, but every rule carries fixtures).
2. Its battery as reusable workflows with the kind's suffix
   (`app-checks-node.yml`, …): generic steps that take `kind` as an input,
   call `scripts/kind.sh` for the settings and `scripts/review-rules.php
   --kind node-app` for the rules. The checks of the wordpress-plugin kind
   are the model.
3. If its rules read another language, an adapter in the engine (see
   above), with tests.
4. Its caller templates in `workflow-templates/`, its row in the table at
   the top of this page, and its name where
   [`docs/adopting.md`](../docs/adopting.md) lists the kinds.

`python3 scripts/policy.py --test` checks every pack: its workflows exist,
it names its adapters, it has rules and a review profile.
