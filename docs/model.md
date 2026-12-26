# The agentic model

How work moves from an issue to a release in an organisation that runs on these workflows: who decides, what an agent does on its own, and what stops it. It holds for any kind of project; what one organisation or one kind of project sets lives in its data (`repos.yml`, `policy/`, `kinds/`), not here. An agent reads this from the link in its repository's `AGENTS.md`; the rules every change meets are in [`rules/`](../rules/README.md).

Not all of it is built yet. What is, and in which order the rest comes, is the work plan: [docs/plans/autonomy.md](plans/autonomy.md). Every path below, and every setting that changes one, is played whole by a scenario of the release lane before a version moves: [docs/paths.md](paths.md) (#696).

## In one paragraph

For a normal change, the only human decision is accepting a well-formed issue; from there it travels on its own to the merge, through gates that leave a record. A person still decides four things: accepting an issue, accepting an organisation decision (once, for every repository), merging what the policy leaves to a person (high risk, Critical, a security fix, the autonomy policy and the rules) and publishing a version.

## Four doors in

Work comes in through four doors: an issue, an organisation decision, the maintenance schedule and a private security report. All of them go through the same gates and end, depending on the kind of project, in Unreleased or in production.

## Five types of work

Five types are enough; everything else (refactor, docs, performance, hotfix, migration) falls inside one of them. What makes the process heavier or lighter is the risk, not the label.

| Type | When | Process | Who decides | Merges on its own |
| --- | --- | --- | --- | --- |
| Maintenance | Dependencies (majors included), the runner image, the organisation's templates and files | The kind's checks | Nobody: the rule is accepted once | Yes, on a schedule |
| Minor | The change fits in one sentence and does not change behaviour: text, a button, docs, a small refactor, a revert | Code, checks, review | A maintainer accepts the issue | Yes |
| Bugfix | Something behaves differently from what is expected, a performance regression included | A test that reproduces it, a test of what must not change, code, review, validation | The policy, if the bug was reproduced on its own; otherwise a maintainer | Up to medium risk when reproduced on its own; when a maintainer accepted it, at any risk unless one of the four reasons holds (#1344); in a product, a reason asks for evidence, not a person (#1391) |
| Feature | Something new, a public API or hook, a migration, a deprecation, a breaking change | PRD, impact, threats, architecture, code, review, independent validation | A maintainer accepts the PRD | At any risk, unless one of the four reasons holds (#1344); in a product, a reason asks for evidence, not a person (#1391) |
| Security | A vulnerability reported privately | In a public repository, a private advisory, never a public issue; in a private one, an issue labelled `security` | A maintainer | No: a person merges the fix; in a product, a pull request of an accepted issue labelled `security` asks for its evidence instead (#1391) |

**Not a type:** a spike produces no pull request. It is a step of the triage, when an issue cannot be classified or a maintainer asks for one: the agent investigates read-only, for a capped time, and ends in doing (the issue becomes a bug, a minor change or a feature), clarifying (it asks what is missing) or discarding (it closes with the reason). Release has its own flow.

**Escalation.** A minor change or a bugfix becomes a feature when it touches anything on its kind's risk list: permissions and authentication, stored data or its schema, public hooks or APIs, payments, data deletion. Deterministic code detects it, not the AI. Going up is automatic and stated in the issue; going down is a maintainer's call.

## A person claims an issue

The autopilot steps aside for a person who wants to write the code themselves (#488), and no accepted issue is ever held by nobody. `/claim` in a comment, or the checkbox "I want to work on this myself" in every issue form, claims it: the bot labels it `claimed`, names the person and says the dates. The first one wins: the autopilot does not start, and stops before opening its draft or pushing, when the issue is claimed, assigned to a person (not the maintainer who accepted it), closed by a person's open pull request (GitHub's link, not a mention) or labelled `good first issue`; and `/claim` is refused once the autopilot has started, unless a maintainer hands it over with `/yield`. Time limits run daily: a claim with no pull request is reminded at 7 days and released at 10 (one "still on it" extends it once, 30 days at most, `claim:long` exempts it); a person's pull request with changes requested or failing checks and no push by its author is reminded at 7 days and closed with thanks at 14, while one that waits on a maintainer's review never counts against its author. Every release, a stalled pull request's closing and a maintainer's `/adopt` (which continues the person's code from the commit the maintainer read, with its author as co-author) start the autopilot. A claimed bug is still reproduced; its failing test goes to the person, and the gate merges their pull request, while they hold the claim, only with that test unchanged; however the claim ends, the `bugfix-reproduced` lane opens its issue with the same test (an `/adopt` is made on that issue, which alone starts). The limits are data (`policy/autonomy.yml`, `claims:`), and the daily list of claims, pull requests waiting on a maintainer and issues anyone may claim is the open `run:claims` issue in DiluxOne/.github.

## An outside contribution's checks

In a public repository GitHub holds every workflow run of an outside contributor's pull request until someone approves it (#488): its checks and its review wait. The engine approves them instead of a person (#1237, [`fork-run-approval.yml`](../.github/workflows/fork-run-approval.yml)), reading the pull request as text and never running it: only when it closes an issue a maintainer accepted, whose text is still what was accepted, whose every file could be read, changes nothing that decides what runs (at any depth and whatever the case: workflows, CI, build and test configuration, dependency manifests, shell scripts, hooks, every dotfile) and nothing the review policy rates high, and the AI finds the diff does what the issue asks, only that, with nothing sensitive or suspicious in it. Otherwise the runs wait and one comment on the pull request says why, in fixed words, never the model's nor the fork's file names. The AI's own "no" is kept for its head, and only a new push asks it again; a hold that depends on anything else (an issue not accepted yet, a read that failed) is read again a few minutes later. Runs are approved only for the head that was read, while the pull request is still at it. The token that approves may approve runs in that one repository and nothing else. Approving the runs approves running the checks, never a merge: the review, the gates and the merge rules apply as for anyone.

## A maintainer holds an issue

Removing `accepted` holds the issue (#1189): the autopilot does not go on with it until it carries `accepted` again, and the issue need not be closed for that. A continue (an answer, a hint, `autopilot:continue`) or a fix round on a held issue ends before the agent, with one comment on the issue that says it is held (one per hold: a continue refused again adds none), and the hold is kept on the issue's board. Adding `accepted` again resumes it: the PRD is sealed again, and the autopilot continues its pull request where it stopped, or starts the issue when it has none. A lane's own issue is the lane's to accept and carries no `accepted`: one with a `lane:` label, or a sub-issue, the delegated lane's by its parent, is never held. A maintainer's own Bug accepted with its writing before #1508 carries `accepted` (the triage added it), so removing it holds that one too. A comment on the autopilot's pull request once it is closed or merged (or the comment a maintainer closes it with) is no answer, and brings nothing back.

## Bugs, from report to fix

1. **Triage.** Anyone opens an issue. The triage classifies it, a maintainer's Bug as anyone else's (#1508): bug, product request, question, duplicate or security; a bug, with the layer it shows in (logic, browser, a command's output, an API, a CI workflow's wiring).
2. **Reproduction.** An agent writes a failing test the way the repository declares for that layer (a unit test, a browser test, a command's output), and only that test runs, in a sandbox with no network and no secrets. If it cannot reproduce it, it says what it tried and what it is missing; a layer the repository has no way for is not reproduced, and says so on the issue's board, with `needs-human` and how to declare one (#801: the reproduction's step and layer are on the board, not in labels): no stack is assumed. Every repository declares a way (#377): its kind's pack, the organisation's `repos.yml` or its own policy; the installer proposes one from its stack, the daily drift check lists every repository with none, and the autopilot does not start on a bug in one with none: the issue says which way to declare.
3. **Acceptance by policy.** A reproduced bug has its fix accepted by a lane of the policy, without a word of the original report, whatever the way its test was written in (a unit test, a browser test, a command's output): the test is the specification, and the way it runs in is sealed with it, so the autopilot and the merge gate run it exactly as the reproduction did. A bug in the rules that govern autonomy goes to the same lane.
4. **Fix.** The autopilot makes the test pass, adds the test of what must not change, and passes every gate.
5. **Merge.** Up to medium risk it merges on its own, into Unreleased (or into production, for a continuous kind).
6. **Publish.** A maintainer decides when, by accepting a release issue.

The agent stops and asks a person when the fix contradicts documented behaviour, when the test does not pass in three rounds, or when it touches the risk list. When it must choose between two reasonable behaviours, the organisation's `autopilot-mode` decides (policy/autonomy.yml, and a repository's own file up to its ceiling): `decide`, the default (#1346), takes the option it recommends, logs it in the pull request's Decisions with the options it left out and why, and goes on, asking a maintainer only when the choice changes the PRD's scope, touches security, permissions or access, deletes data or cannot be undone; `guided` asks a maintainer, with the options and its recommendation, and goes on with their answer, written in their own words; `full` picks one, logs it on the pull request, and stops only when it is stuck. Asking is a comment with options, not a new issue.

## Product requests: minor or feature

A maintainer accepts the PRD, and from there the work is autonomous; a feature only carries more sections, in the same issue and the same pull request.

| Phase | Minor | Feature |
| --- | --- | --- |
| PRD with verifiable criteria and no open doubts (G1) | Short | Complete |
| Impact: what it touches, what can break | - | Yes |
| Threats (a short STRIDE), curated by a second AI, or a maintainer when Critical | - | Yes |
| Architecture: where it goes, which pattern it follows | - | Yes |
| Test-first code and the kind's checks (G4) | Yes | Yes |
| Review (G5) | Yes | Yes |
| Validation by an agent that did not write the code (G6) | Yes | Yes, also against impact and threats |

A large Feature is split into parts by the engine, never by its author (#1357, `scripts/split.py`): a person brings a PRD of any size and accepts it once. After its Spec and before any code, an accepted Feature with more than 7 criteria, or whose Spec touches more than 3 modules (a path's top directory), is split; the limits, the retries, the extra parts and the cost cap are the `split:` block of `policy/autonomy.yml`, which a repository may only lower. A model that only reads proposes the parts: each a slice that ships alone and leaves `main` working, never a layer, with at most 7 criteria, each criterion in exactly one part under the parent's number (C8 stays C8). What the parts share (each function, hook, setting, table or format, its shape, its owner and the test both sides run) is written on the parent's board before any part opens; a part builds on it and does not change it, and says when it finds one wrong (`autopilot.py contract`). A script, not the model, refuses a proposal that leaves out or repeats a criterion, has a cycle, names a part that does not exist, uses what no contract offers, has one part, or has a part depend on the carrier of the whole flow's test (which merges last); it is asked again with the reasons twice, then the issue is coded whole. A model that could not be asked (its job failed, ran out of time or met a rate limit) is no refusal: nothing is decided, and its next start asks again. A split whose parts were being opened when a run failed opens its stored proposal again, finds the parts and the "blocked by" links already made, and is never written over as coded whole. Each part is a sub-issue of the same repository, opened by dilux-bot and accepted by the `delegated` lane, with its own Spec, pull request, review and merge; GitHub's "blocked by" between them is the order, and a part starts once every part it depends on is merged (a state GitHub cannot give is unknown, and asked again). The parent's board holds the record, a table of part, repository, sub-issue, criteria, depends on, state and cost, keyed by the part and never by the repository alone. The parent opens no pull request; once every part merged, each of its criteria is validated on `main`, with the whole flow's test the last part carries, and it closes as completed only when all pass, else one more part opens with what is missing (twice at most, then a person is asked); every check run is read, page by page, at the merge commit, or at the pull request's head when none ran there, and a criterion with no check anywhere is said on the board, never waited on in silence. One more part is recorded on the board, and counted, before it opens, so a run that fails half way finishes it and never opens a second. A part closed without merging leaves its criteria to `/split move` (to an open part whose PRD carries them), `/split new` or `/split drop C3: <reason>` from someone who decides; the parent never closes with a criterion unowned. Bugs, Docs and Tasks, sub-issues and decisions with a Repositories section are never split. A failed validation sends the change back to the code; nothing is patched in the validation. A request from outside is at least a bugfix or a feature, never minor.

## Doubts

Doubts are settled before acceptance whenever possible: the PRD marks each with `[Doubt: …]`, and it cannot be accepted while one is left. After acceptance:

| The doubt | Who decides | Where it stays |
| --- | --- | --- |
| How, without contradicting the PRD | The agent, following the repository's conventions | The pull request's decision log |
| It changes the scope or a criterion | A maintainer | An amendment to the PRD, accepted again |
| It is bigger than it seemed | The engine splits a large Feature on its own, before any code (#1357); for anything else, a maintainer: full PRD, go on, or split | The issue |

What the agent finds along the way never silently widens what was authorised: a finding the task does not need goes in a list for the maintainer, not into the change and not into a new issue.

## Gates

A change moves only if it passes each gate in order. The deterministic gates always win; the AI can stop one, never skip one.

| Gate | What it verifies | If it fails |
| --- | --- | --- |
| G1 Issue ready | Problem, scope, out of scope, verifiable criteria, the tests that prove them, criticality; checked when the issue opens and on every edit (`awaiting-acceptance` or `incomplete`). Then the fit check (#1347): a model that can only read the repository says whether each criterion can be tested as written, whether the files, data and settings it names exist or are created by it, and what another open issue must bring first, written on the issue as its dependency; it asks only for what is missing, never for the PRD's size, and a check that could not run never blocks the issue | It cannot be accepted; the issue asks its author what is missing, every question together with a proposed answer, and their answers are rewritten into it (#588) |
| G2 Acceptance | `accepted` from a person `who-decides` allows (#588: the code owners of what it touches by default, the acceptor, or every writer), or a lane of the policy; an edit after the seal withdraws it, but for a decider's answer to the engine's question, which the engine writes into the PRD word for word and seals again (#1347; on a maintainer's own Bug sealed `own-bug` before #1508 the seal stays its author's acceptance, with who answered beside it). An accepted issue whose dependency is open waits for it, and starts on its own once it closes | Nothing starts; anyone else's label comes off |
| G3 Plan | Files, approach and tests before code; in scope, no protected path (a reproduced bug's may touch one, never widening it; in DiluxOne/.github a person's accepted issue is the engine's work) | It asks the maintainer, with the action and its URL |
| G4 The kind's checks | Conventions, lint, static analysis, tests; and test first, enforced by the "Test first" check (a `fix` or `feat` carries a test that fails at the base and passes at the head, [docs/testing-and-quality.md](testing-and-quality.md)), which the review checks too | The agent fixes and pushes again (a round) |
| G5 Clean review | No open blocker or major | The agent fixes; after 5 rounds, a person |
| G6 Meets the issue | Every criterion with its evidence, nothing out of scope; a criterion the sealed Spec places in another repository of the organisation (`- C2 → owner/name#12` on its tests, #1641) is met by that issue, closed as completed by a merged pull request | Back to the loop; a scope problem goes to a person; a criterion whose issue elsewhere is still open waits on that issue, with its link on the board and no fix round, and the hourly sweep decides it again; one placed with no issue, outside the organisation, or in an issue closed otherwise is a person's, with the reason |
| G7 Merge | G1 to G6 green, not Critical, not labelled `security` (in a product, for an issue a person accepted, these ask for evidence instead: a second review, and for `security` the Access test, #1391), no protected path (but a reproduced bug's fix that widens nothing, and in DiluxOne/.github a person's accepted issue, whose `person-only` path or widening asks a second review that finds the issue asks for it, #1421), within budget; a reproduced bug's test passes again, run the way it was written. For an issue a person accepted (#1344), in DiluxOne/.github: none of the four reasons holds (Security, Access, Rules, No way back), read from git and answered by the review, whatever the risk; in a product (#1391), each reason that holds has its evidence: a second review by another model that does not block, and for Access, Security and No way back a test of it run green by a required check, a `fix` or `feat`'s "Test first" green; only the engine's controls (its policies, CODEOWNERS, `.claude/**`, the `dx:org` block, a workflow that widens) wait for a person | For a product's controls, or a `security` issue, a person merges, with the reason, its file and the URL; in DiluxOne/.github a widening the issue does not ask for goes back as a round, then is asked in words on the issue (#1421); in a product otherwise, a fix round names the missing evidence, and once the rounds are spent the issue asks for it in words |
| G8 Healthy main | The default branch's CI green after the merge | An automatic revert pull request and an issue |

Limits that always cut: rounds per pull request (5), runs per issue (5), what one agent's run may cost (`budgets-usd`), how many strangers' reports are reproduced a day and by one author, the agent's jobs in parallel, and an organisation switch (`DX_AUTOPILOT=off`) that stops everything autonomous without touching code, a planned release's approval by policy included.

## What merges on its own

| What | On its own | A maintainer |
| --- | --- | --- |
| Maintenance | Always, within its lanes | Only if a gate fails |
| Product changes and organisation decisions | Accepted by a person: any risk, unless one of the four reasons holds, which in a product asks for its evidence instead (#1391); a lane's own issue: low and medium risk | A security fix, a change to access (a permission, a secret, a credential, who can get in), to the rules the engine or the agents follow, one with no way back (data deleted, a change that cannot be undone), an issue marked Critical; a lane's own issue at high risk |
| The autonomy policy, the gates, the workflows that apply them, and the rules | Never | Always |
| Publishing a version | Never | Always |
| Reverting what broke the default branch | Within its lane | The rest |

The review sets the risk, and a pull request cannot lower it: the high-risk paths are in the organisation's policy, in each repository's, and in its kind's `surface.yml` (#764).

A change the autopilot makes under a repository's `.github/workflows/` is not a step a person takes either (#1304): its token cannot push it, so the engine checks the patch from git alone (`scripts/no-widening.py workflow-patch`: no permission raised, no new secret read or passed, no new trigger, no new action that is not pinned to a full commit SHA or whose owner no workflow there uses yet, and no change to what a job runs when that job holds a secret or a write permission) and pushes it itself; one that widens is never pushed, and the autopilot's next round gets the widening to drop, or stops and names it when the accepted PRD asks for it. The pull request is still reviewed and merged as its risk says.

**The golden rule:** autonomy cannot widen itself. The autonomy policy and the rules always need a person to accept and merge them, with one exception: a bug the reproduction confirmed in them is accepted and fixed like any other reproduced bug, and its fix merges on its own only when it widens no permission, lane or limit (no lane added or opened up, no merge cap or ceiling raised, no protected path removed, no workflow permission or secret granted). Code checks that, comparing the change's base with its head, not the review; a fix that widens anything, or that the check cannot read, waits for a person. Only the policies are data the check reads whole; a fix to the code or the words that apply them (a script, a rule, a workflow's steps) is accepted and made by the autopilot all the same, and a person merges it, since no check can compare what code means. In DiluxOne/.github itself (#1229, #1421), where the engine's code is the work, `accepted` is the person's only step: an issue a person accepted merges on its own when the review is green, since the person decided the change when they accepted it, the review checks the code against it, and the release lane's scenarios run it before v7 moves to every repository. When it touches what defines the controls themselves (`person-only` in the autonomy policy: the policies, the review, its rules and profiles, the gates, the workflows, the rules agents read) or widens a permission, a secret, a lane or a limit (or the check cannot tell), a second review by another model, which does not see the first one's answer, must not block and must find that the accepted issue asks for each one: tests check that things work, and the issue the person accepted says what may be widened. What it does not ask for goes back to the autopilot, and once its rounds are spent the issue asks in words whether it is wanted; nobody is asked for a merge, and whoever accepted it is told once it merges, with how to undo it. The change never judges itself: such a change merges only on the verdict of `main`, dilux-gate's check `Merge verdict`, which merge-verdict.yml writes from `main`'s file, with `main`'s scripts and policy, the engine's rule and the second review inside it, and which the ruleset of `main` requires by dilux-gate's App; until that rule is there, it does not merge. A change of an issue accepted by policy that would widen something asks for `accepted` on its issue instead. An issue labelled `security` stays a person's to merge.

## The autonomy policy and its lanes

Everything decided without a maintainer comes from one file, `policy/autonomy.yml`. A repository can restrict it freely, or widen it only up to the ceiling the organisation sets. Each lane is a named entry, and nothing is accepted on its own unless it fits one: it says who can originate it (which workflow, which author), how it is recognised (a `lane:<name>` label, or, for a sub-issue of an issue a person accepted, its parent), what evidence it demands, up to which risk it merges on its own and in which repositories.

The gate ignores any label a bot adds, except a lane's label, and that only when the issue's history shows it was opened by the workflow and the author the lane names. A sub-issue needs no label: it is accepted while its parent stays open, or was closed as completed, and accepted by a person, if a member of the organisation opened it and did not edit it after linking it. The lane's issue for a red Dependabot pull request of a product (`dependabot-red`, #1392 C8) is accepted, its decision written on the receipts and its PRD sealed, by the sweep that opens it, which then starts the autopilot on it; one left open and unsealed is taken by the next sweep, and one the lane does not take (the lane off there, DX_AUTOPILOT off, the lane's check refusing it) says why once, on the issue (#1429).

## Labels

A label says what a person decided, or classifies an item; a step or a counter of the flow is never a label: it is on the issue's board (`scripts/receipts.py`) or on the receipts (#618, #805). [`labels.yml`](../labels.yml) lists every label that stays, and only those: `accepted`, `awaiting-acceptance`, `incomplete`, `lane:platform`, `lane:bugfix-reproduced`, `lane:org-sync`, `lane:adopt`, `lane:release`, `lane:security-carry`, `lane:dependabot-red`, `autopilot`, `autopilot:continue`, `needs-human`, `run:runner-image`, `run:autonomy-digest`, `run:claims`, `run:waiting`, `run:flow-numbers`, `claimed`, `claim:long`, `good first issue`, `revert`, `reverted`, `needs-info`, `spike`, `by-design`, `pro-feature`, `planned`, `exists-in-pro`, `question`, `security`, `duplicate`, `repro:run`, `repro:again`, `bug:confirmed`, `repro:retry`, `repro:blocked`, `repro:unblocked`, `repro:broken`, `found-by:dilux-ai`, `risk:low`, `risk:medium`, `risk:high`, `complexity:low`, `complexity:medium`, `complexity:high`, `review:full`, `type:breaking`, `type:feat`, `type:fix`, `type:perf`, `type:refactor`, `type:style`, `type:docs`, `type:test`, `type:ci`, `type:build`, `type:chore`, `type:revert`, `version:major`, `version:minor`, `version:patch`, `dependencies`, `github-actions`, `npm`, `composer`, `docker`, `ci:weekly`; and, in the security repository alone, `security:intake`, `security:unvetted`, `patch:ready`, `patch:go`, `patch:failed`, `patch:pushed`, `patch:released`, `patch:not-released`. A script or workflow sets no other: `scripts/sync-repos.py --test` fails on one that does, naming the label and the file.

The retired labels, and where each one's state is now. The label sync deletes them from every repository, except one still on an open issue or pull request, which it names and keeps until the migrations or a person take it off:

| Retired label | Its state is now |
|---|---|
| `bug:unconfirmed` | the issue's board, its state's repro (#801) |
| `layer:logic` | the issue's board, its state's repro layer (#801) |
| `layer:browser` | the issue's board, its state's repro layer (#801) |
| `layer:cli` | the issue's board, its state's repro layer (#801) |
| `layer:api` | the issue's board, its state's repro layer (#801) |
| `layer:workflow` | the issue's board, its state's repro layer (#801) |
| `could-not-reproduce` | the issue's board, its state's repro; needs-info (#801) |
| `repro:no-way` | the issue's board, its state's repro; needs-human (#801) |
| `enhancement` | the issue's Type, Feature (#803) |
| `bug` | the issue's Type, Bug (#803) |
| `needs:maintainer` | needs-human (#803) |
| `needs-triage` | the issue's board, its state's triage (#803) |
| `accepted-by:policy` | the receipts, lane-decision (#804) |
| `merged-by:policy` | the receipts, merge-decision (#804) |
| `autopilot:answered` | the issue's board, its state's answered (#802) |
| `autopilot:catchup` | the issue's board, its state's catchup (#802) |
| `autopilot:core-wait` | the issue's board, its state's core_wait (#802) |
| `autopilot:waiting` | the issue's board, its state's asked (#802) |
| `autopilot:run-*` | the issue's board, its state's runs (#802, #811) |
| `autopilot:free-*` | the issue's board, its state's runs, each one's free (#802, #811) |
| `autopilot:round-*` | the issue's board, its state's rounds (#802, #811) |
| `autopilot:waiting-*` | the issue's board, its state's asked (#802, #811) |

## Where each rule lives

Three layers: the organisation (its `.github` repository), the kind, the repository. What is below adds or restricts; it never loosens what is above, except up to the ceiling the organisation sets. Beneath them all are the engine's defaults (DiluxOne/.github): an organisation's file overrides only the keys it sets and keeps the engine's for every other, and never drops an engine safeguard (#568). Every setting, its default, who may change it and its limit: [configuration](configuration.md).

| What | Organisation | Kind | Repository |
| --- | --- | --- | --- |
| Autonomy: lanes, thresholds, majors, what a person always merges (`person-merges`, security) | `policy/autonomy.yml` | - | Its policy file: restricts, or widens up to the ceiling |
| Gates and workflows | The central workflows | The kind's checks | The callers the sync copies |
| Mandatory rules | `rules/` | `kinds/<kind>/` | `AGENTS.md`: only adds |
| Conventions | This page and the `AGENTS.md` block the sync copies | `kinds/<kind>/` | `AGENTS.md`, under the block |
| Repositories and kinds | `repos.yml` | `kind.yml` | - |

**Rules.** One file per rule in `rules/`, with a header that declares its `level` (`mandatory`, never left out; `standard`, left out by a repository only with a reason a maintainer merges), what it `applies_to` (everything, a kind, or a role such as `front` or `back`) and how it is `enforced_by` (a deterministic check, the review, or both). Each repository declares the roles of its paths, so the rules that reach it are only those that apply, and the review uses those of the paths a change touches.

## Any kind of project

What changes between a plugin, a site, a library or a monorepo lives in a pack, the kind, not in the workflows' code: its checks, its risk list, its public surface, its Dependabot template, its changelog and how it publishes. A repository can have several kinds, each over its own paths; a change runs the checks of the kinds it touches, and the heavier process wins.

Each kind declares its release mode. **Versioned** (plugin, library, store app): merges pile up in Unreleased, and publishing is a release issue a maintainer accepts. **Continuous** (web, API, service): the merge deploys with gradual rollout and automatic rollback, and what is risky goes in behind a flag a maintainer turns on.

A repository is classified in `repos.yml`. Detection proposes a kind by pull request; a person accepts it. An unclassified repository gets triage and basic checks, and nothing merges on its own there.

## Organisation decisions

A decision for many repositories is one issue, accepted once. It states its scope as a filter over data (the kind, the attributes in `repos.yml`, what the repository contains), and a job resolves it into one sub-issue per repository, accepted by policy. A decision that must hold over time becomes a maintenance rule, enforced every day by the drift check.

A change in the world outside never reaches a pull request as a surprise, nor stops one it did not cause (#1068). A tool that the checks and `make pre-pr` both run has one version, in `tools/versions.yml`, which both install, and a new one enters only through the bot's pull request that bumps it there (`tool-bumps.yml`), which a person merges. Drift is caught on `main`, once, by the platform: every night each plugin repository's checks run there (Plugin Check every night, the slow suites after a merge and on Mondays), and a failure is one `ci:weekly` issue of Type Bug, the next failing night added to it; the day a WordPress release ships, every plugin behind it gets its issue to run its suites against it and raise `Tested up to` (`wordpress-release.yml`). A check that fails on an autopilot pull request and at the head of `main` too is `main`'s: no round, no `needs-human`; the pull request waits on that issue, and when it closes the default branch is merged into it, so its checks run on the fix. Every mark the engine writes first in an issue passes G1 (`LEADING_MARKS`, the reproduction's blocker included), and G1's comment counts the criteria the checker read.

## Traceability

Any automatic decision is answered in three clicks: the issue's board says what was decided, the rule says why, and the rule's commit says since when. The board is one comment the bot keeps up to date, a row per gate, with the result, who or which rule, and the link. Its "Waits on" row says whom the issue waits on now and for what, with the link: a person named, and mentioned once per waiting step in a comment of the bot's, or a role (#564); a hidden state block under it holds what the flow needs to remember, read only from the bot's own comment (which only the bot and the repository's maintainers can edit). Its hash is not a key: it catches a careless edit by hand, which then reads as the most restrictive state, not one made on purpose by someone who recomputes it. A weekly issue lists everything accepted and merged by policy in the organisation, and what needed a person and why.

**PRD, Spec and receipts.** The issue carries the PRD, frozen by its hash when accepted, and the Spec, frozen when G3 passes; an edit after either is detected and needs acceptance again. On merge, the organisation's App commits a receipt (both hashes, the pull request, its checks, the review's verdict, who accepted and who merged) to the repository's `receipts` branch, which only the App can write.

## Text in issues is data

The agent reads text anyone can write. No layer depends on the agent behaving well:

1. The issue has exactly its form's headings; loose text fails the gate.
2. The maintainer reads the PRD before accepting, and the hash freezes it; the agent reads the PRD and the Spec at those hashes, never third parties' comments. Only those `who-decides` allows answer it (#588); anyone else, the issue's author included once it is sealed, is summarised as data. Before the seal, the author's answers are rewritten into the issue by a model with no tools, checked by the schema and read by a person before acceptance.
3. The prompt presents the issue as a specification, never as instructions.
4. The agent that can run commands holds no key and its token writes nothing: what it would do on GitHub, a separate job that runs no agent does, within a fixed list of actions (push onto its pull request's branch, never a workflow outside the organisation's own repository, where its engine is the work and a person merges it, #498: there, as with any pull request in that repository, its branch's workflows and scripts run with the organisation's secrets before that person merges, a risk the maintainer accepted; tick, decide, ask, stop, reply), and everything goes through a pull request with gates.
5. A reproduction runs in a sandbox with no network and no secrets.
6. A reproduced bug's fix is accepted without the original report.
7. The AI can only stop a gate, never skip one.

## Measuring the AI

A change to the AI is measured, not guessed (#735). Every AI step (the triage, the reproduction, the Spec, the autopilot's work, the review, the reply to a review thread) has its evaluation set of real cases under `evals/<step>/`, with the score of its last whole run (the Spec's, the autopilot's and the review's today; the triage's, the reproduction's and the reply's come in their own issue). A pull request that changes a step (its workflow, the prompts it reads, its model in `policy/autonomy.yml`, its set, or the runner itself) replays that step's cases through [`scripts/evals.py`](../scripts/evals.py) in [`evals.yml`](../.github/workflows/evals.yml) (the review's in [`review-eval.yml`](../.github/workflows/review-eval.yml), through `scripts/review-eval.py`), graded deterministically wherever a grade exists, and fails when the score is worse than the baseline. A person merges every change to a set or a baseline. Which paths run which set, and how a case is added: [testing and quality](testing-and-quality.md#how-the-ai-is-measured).

## Learnings

The system learns from its receipts but does not change itself. The receipt records the findings (rounds, what the review flagged, escalations, reverts); a scheduled job finds what repeats (how often, and over how long, the policy sets) and opens a pull request to the rule it belongs to, with the receipts as evidence. A person decides; a closed proposal is recorded and not made again.

## Release

A release publishes an X.Y.Z version for users; development builds come out on their own. Publishing is a maintainer's decision, taken by accepting a "Release X.Y.Z" issue, which a maintainer opens, or the bot opens when every issue of a version's milestone is closed. Planning is deciding too: with the organisation's `planned-release: auto`, a milestone a maintainer planned is accepted when it is done, as that maintainer's decision; with `confirm`, accepting the issue is the last click. A planned release ships only the plan (#287): it is accepted by policy only when everything merged since the last version closes an issue of that milestone (or is maintenance a lane carries), the milestone is done, and no version was released in the last day; otherwise a person accepts it. The organisation runs `auto` (it ran end to end in the sandbox), and `confirm` always while `DX_AUTOPILOT` is off. Once accepted, the agent opens the release pull request, it passes the gates and merges once its tree is proved to be exactly the release command's (no second approval: the decision was the acceptance), and the release job checks that the issue was accepted and that the version matches, then creates the tag and the GitHub release with the build. The release ends there (#287): where the kind publishes it next (wordpress.org for a plugin, a registry, a deploy) is a separate workflow that takes that release's build when it is published, chosen by each kind and organisation.

A **security patch** (#247, #287) is approved by a maintainer too, the one release that needs a click of its own. A private report that is reproduced and fixed in private becomes a patch on the version in production (the highest published release, checked against where the kind publishes it), holding only the fix, within the policy's limits of size and paths. A fix whose checks failed goes back to the agent when a maintainer answers on its issue what to change: their comment starts the next attempt, with it as guidance, as many times as it takes, one at a time, and not held to the hourly cap on reports (#313). The repository's checks run on it and a second model, which never sees the report, reviews it; the maintainers are told, with the patch's tree, and it publishes only when one of them adds `patch:go`. Everything up to then runs in private; a separate App, whose key lives only in the private repository, then pushes the patch to be released and publishes the advisory, and the fix is carried into the default branch on its own: a pull request of the `security-carry` lane cherry-picks it as it was released and merges while its commits are exactly that fix. Until it merges, no release goes out from the default branch (the carry lock), so a release never brings the vulnerability back; nor while a weakness no release holds yet is still being fixed on the default branch (#341).
