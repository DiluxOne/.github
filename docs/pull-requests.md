# What happens on a pull request

The path every change takes in a DiluxOne repository, step by step. The short version, with a diagram, is in the [README](../README.md).

0. **An accepted issue first.** Every pull request, a maintainer's too,
   closes an issue a maintainer accepted: the description says
   `Closes #12` (or the issue is linked under *Development*), and the issue
   is open, in the same repository and carries the `accepted` label, added
   by a person. A bot's label never counts, so no automation can accept an
   issue, and only people with triage access or more can label one. The one
   exception is explicit and narrow: a lane of the autonomy policy
   ([`policy/autonomy.yml`](../policy/autonomy.yml), read by
   [`scripts/autonomy.py`](../scripts/autonomy.py)) accepts an issue that
   its App opened from one of its own workflows' runs, named in the issue
   and checked against the API, never on a label alone. The `org-sync`
   lane (#155) accepts the Task issue `scripts/sync-repos.py` opens
   (`files`, `callers`) from a maintainer's machine: opened and labelled by
   a person the lane names, never edited, naming a commit merged here and
   the fingerprint of the files the run wrote, which its pull request's
   files must give again, from the run's branch, touching only the paths
   that kind of run writes; never in this repository. `issue-accepted.yml`
   says on the issue when a lane accepts it, with the lane's decision on the
   receipts (#804), and the gate asks again on the pull request.
   A sub-issue of an issue a person accepted is accepted by the
   `delegated` lane (#189): its parent open, or closed as completed, and accepted by a person, the
   sub-issue opened by a member of the organisation (or dilux-bot) and not
   edited after it was linked by anyone but dilux-bot (its own edits, its
   board and its seal, read from the issue's edit history, #598), so one decision for several repositories
   needs one acceptance. A repository's own
   `.github/autonomy.yml` can make that stricter, or raise what a lane
   merges on its own up to the lane's `ceiling` (#188; human-issue and
   delegated: high by default since #1344, so a repository can only lower
   it), and the organisation
   variable `DX_AUTOPILOT=off` stops every lane. When a person accepts an
   issue its PRD is sealed (its SHA-256 on the repository's `receipts`
   branch, [`scripts/receipts.py`](../scripts/receipts.py)); a PRD edited
   after that fails the gate until a maintainer accepts it again, and so does
   a seal that cannot be read. An acceptance whose sealing failed is sealed
   by the engine when it takes the issue up, in the name of whoever accepted
   it, two hours after the acceptance at the earliest, if neither its text
   nor its title changed since, nor what blocks it but by someone who
   decides, and its dependencies pass the same check (#1653). An issue a lane accepted has its
   lane decision on the receipts (#804); its gate checks its origin instead
   of a person's label. A reproduced bug is the first lane that reaches the autopilot
   (#84): when the reproduction's test fails, dilux-bot opens an issue of
   its own for the fix (`lane:bugfix-reproduced`), whose PRD is fixed text
   and the reproduction's facts, never the report's words, with that test,
   its SHA-256 and its branch as the specification; the lane accepts it from
   GitHub's history, the workflow seals its PRD as accepted by the policy,
   and the autopilot starts. When someone who decides accepted the report,
   that `accepted` is the only one (#1763): it carries the lane's fix too
   while the report's title and text stay as they were accepted
   (`scripts/autopilot.py` `report_accepted`), the second review reads the
   report as the asking issue, and a fix that needs an `accepted` nobody gave
   asks for it once, on the report. The lane fixes what its test exercises;
   the autopilot's own run on the report takes the criteria no test covers
   yet, once the lane's pull request merges or closes, with nobody adding
   anything. The report's board says what it waits for and what is not met,
   and the report closes once nothing is left and no fix of it is open. A
   report nobody accepted closes with its lane's fix. A report the triage
   reads as a request is
   retyped Feature instead and waits for a person; one that does not
   reproduce gets what was tried and what would settle it, and waits. The
   issue's **Type** (GitHub's own field: the organisation's Feature, Bug,
   Task and Docs) must fit the pull request's: a `feat` (or any `!`) closes
   a Feature, a `fix` a Bug; the issue forms set it (bug → Bug, feature →
   Feature, docs → Docs, maintenance task → Task, release → Task) and a maintainer corrects
   it when accepting. Priority and Projects are the maintainer's, set when
   accepting. The issue is assigned to whoever accepted it, unless it has
   an assignee, and passes to the member of the organisation who opens the
   pull request that closes it; an outside contributor's or a bot's pull
   request leaves it as it is (#73, `pull-request-assignee.yml`). So an
   accepted bug report cannot
   carry a feature in. Bots'
   own pull requests (Dependabot, releases) are exempt. This is where a
   feature that is already planned, or that belongs to a paid add-on, is
   stopped: before anyone writes it, by not accepting its issue. The gate
   is a deterministic step of the conventions check
   ([`scripts/issue-gate.sh`](../scripts/issue-gate.sh), the policy's
   `issue-gate`, read from the base branch), so it runs on forks too, with
   a read-only token. When the issue is accepted after the pull request
   opened, `issue-accepted.yml` re-runs the failed check on its own (GitHub
   does not start the organisation's required workflow on an edit of the
   description); otherwise push, or re-run the job. A claimed bug the
   reproduction confirmed (#488) needs no acceptance while it is claimed:
   the claimant's own pull request passes the gate only with the failing
   test the bot handed them, unchanged (its SHA-256), and the tests make it
   pass. Once the claim ends, that test no longer stands in for an
   acceptance.
1. **Checks.** The conventions (branch name, title, every commit, the
   description's required sections, no "Generated with" footer, relative doc
   links, a change of behaviour with the requirement of `openspec/` that
   describes it, or a line `Behaviour: none, <reason>` under What changes,
   each requirement it adds or changes with a name that is no issue's nor
   criterion's and tests that are there, one of them touched, and an
   `openspec/` its own validator takes (#2039, #2040,
   [`scripts/openspec.py`](../scripts/openspec.py), the rule
   [behaviour-description](../rules/behaviour-description.md); a failure
   where org.yml `behaviour-description` is `required`, everywhere but in
   the test repository, where it is a warning; the autopilot's `finish
   ready` asks it first, #2043), a `docs` title that
   changes only documentation (the
   organisation's `docs-paths` and the kind's), no new public surface (a
   WordPress plugin's settings, options, REST routes, AJAX endpoints, admin
   pages, post types, taxonomies, hooks, shortcodes, blocks: the kind's
   `surface.yml`) in a pull request that is not a `feat` from an author who
   is not trusted, read from the diff alone so it holds on forks (#144,
   [`kinds/`](../kinds/README.md#public-surface)), and at most
   `max-changed-lines-untrusted` (600) lines from an author who is not
   trusted, `composer.lock`, `package-lock.json` and translation files aside;
   an autopilot pull request a maintainer took over, with `needs-human`
   added, `autopilot` removed and a commit of the maintainer's own pushed
   from a clone, counts as the maintainer's, and the organisation's own
   bot, `DX_BOT_LOGIN`, from a branch of the same repository, never a
   fork, has no cap, #361) and the fast gates of the repository's kind of project, among them
   its review rules: what that kind's reviewers sent back before, as data
   ([`kinds/`](../kinds/)). Deterministic, no AI.

   **Where each job runs from.** In the other repositories, the
   organisation's ruleset runs `org-pull-request.yml` from this
   repository's `v7`, never from the pull request. In DiluxOne/.github
   (#1610), a `pull_request` workflow's YAML is the pull request's own, so
   it holds no secret: `pull-request.yml` (on a push) and
   `pull-request-edited.yml` (on an edit of the title or the description)
   run only the checks that need none (the conventions, "Test first", the
   security gate, actionlint and the scripts' tests) and a `record` job
   that leaves the pull request's number and the event's action as an
   artifact. Every job that holds a secret (the assignee, the review and
   its second review, the merge decision, the fix round, the waiting view
   and the screenshots) runs in `pull-request-engine.yml`, which starts on
   `workflow_run` when that run ends, and so always from `main`'s files and
   scripts, reading the pull request as data from the API. It puts its
   jobs' checks on the head under their usual names, and `Merge verdict`
   reads them. An edited description, or `review:full` added and read when
   the review is due, is reviewed there once, from `main`'s files. A fork's
   pull request gets nothing from the engine. `scripts/pr-secrets.py`, in
   CI, fails a workflow that starts on `pull_request` and names a secret,
   naming the file and the job.
2. **Review.** [`scripts/policy.py`](../scripts/policy.py) sets the lowest risk
   the change can have from its paths alone
   ([`policy/review-policy.default.yml`](../policy/review-policy.default.yml) plus
   the repository's `.github/review-policy.yml`; `policy.py --test` checks
   its rules). The paths come from GitHub's files API, checked against git
   by [`scripts/pr-files.py`](../scripts/pr-files.py) (#768): a review
   that starts as the pull request opens can find the API still listing
   nothing, so while git sees a change the API does not list it reads
   again, as `files-wait` in the default policy says (6 reads, 10 seconds
   apart). A diff that really is empty is not waited for: the floor is
   high, with a warning that it changes no file. A list still empty or
   partial after the wait makes the floor high too, and the review's
   summary says "no changed files could be listed". Then Claude reviews it with
   the [review profiles](../review-profiles/) (general, and the kind's
   `kinds/<kind>/review-profile.md`) and the repository's `AGENTS.md`
   and `docs/architecture.md`: inline comments for blockers and majors (each a
   thread to resolve), `risk:*`, `complexity:*` and `type:*` labels (the type of the change read from the diff, which also corrects the title's type token; never `docs` when a file is outside the docs paths the conventions check holds a docs title to; a person's own `type:*` label wins, over the title too), one summary comment
   with what the run cost, red when blocking. It can raise the risk, never
   lower it. It reads the whole change once and only what you pushed since
   its last look after that, spends nothing when the same commit is re-run,
   uses the model and effort the policy names for that floor (read from the
   base branch, so a change cannot pick its own reviewer), skips the
   repository's code rules for text-only changes, and after `max-auto-reviews`
   (5) keeps the last verdict until the `review:full` label asks for more.
   A head that moved only by clean merges of the default branch (git
   recomputes each merge and gets its very tree, no conflict resolved)
   keeps the last verdict, stamped with the new head, when it answers every
   reason, so the merge main brought in does not hand it to a person (#1457).
   Commits that change no file keep it too, when it is not blocking and
   found that the description matches (#1559, `review-count.py kept`). The
   hourly sweep asks once per head (`kept_rereview_head` on the board) for
   the full review of a pull request that waits on a person only because
   its verdict stayed behind such commits; of the autopilot's own with every
   criterion met, behind commits that change files too (#1593), within what
   a pull request's reviews may cost (`budgets-usd.review-per-pr`).
   A verdict from before #1532 that judged the description against an
   empty range (the review incremental, its head an empty commit that is
   no merge, the description found not to match) gets one full review at
   its head from the sweep too (#1539, `empty_rereview_head`), whose new
   run decides it on the latest engine: a sync pull request's issue is then
   accepted on the receipts when its named commit compares `ahead` or
   `identical`, so no maintainer is asked to accept it.
   The autopilot's own pull request whose last review blocked is reviewed
   past that cap, so its fix round's push is read (#1062); a review there
   that finds again exactly what the previous one found stops it with
   `needs-human`, the review and the fix going round in circles. Once a
   pull request's reviews cost `budgets-usd.review-per-pr` ($20,
   policy/autonomy.yml, a repository only lowers it) no review runs, even
   with `review:full`: it adds `needs-human` and says what was spent.
   Drafts and forks are not reviewed; pull requests Dependabot or the
   organisation's App open are (`allowed_bots`).
3. **Merge.** The autopilot works in a draft pull request (#109): the Spec
   as a checklist, a commit per criterion, each box ticked once its commit is
   pushed; the review and the merge decision start when it marks it ready.
   A continue that starts no round says why on the item's board, and what
   the next step is (#1304), and the hourly sweep picks up a draft with no
   round, no commit and no board change for 48 hours: a counted round, or
   the reason on its board. While the autopilot's question waits for a
   maintainer's answer (#1709: `asked` on the issue's board, no `answered`,
   and no comment by someone who decides after it), the hourly sweep starts
   nothing on its pull request, whatever it shows (a red check at its head,
   an idle draft, a draft behind main): no round, no re-run, no update, and
   the board keeps waiting on the question. One whose question cannot be
   read is held the same way until the next sweep. Once a maintainer
   answers in words, the round starts as before. A round's end with the
   question still open keeps the draft a draft, and names the question
   again on both boards; marking it ready refuses while the question waits.
   A change it makes under `.github/workflows/`
   is checked and pushed by the engine itself when it widens nothing
   (`no-widening.py workflow-patch`); one that widens is not pushed, and
   its next round gets the widening to drop. No person is asked for it.
   In a product, one that changes what a job with a secret or a write
   permission runs, in a file the accepted issue names, is pushed once a
   second review approves it before the push (#1786,
   [the model](model.md)).
   A draft whose board still holds a patch recorded before #1305, when a
   person's command pushed it, gets one round from the hourly sweep
   (#1323), which checks it and pushes it or refuses it the same way; a
   ready one's patch is checked by its next fix round.
   A pull request the autopilot opened (#83, label `autopilot`)
   merges by policy when gate G7 passes ([`scripts/autopilot.py`](../scripts/autopilot.py)
   `decide`): the issue is not Critical, no protected path of
   [`policy/autonomy.yml`](../policy/autonomy.yml) changes (but in the
   `bugfix-reproduced` lane, within its `constitution-merge`, when the
   change widens no permission, lane or limit, which only the policies,
   data it reads whole, can show:
   [`scripts/no-widening.py`](../scripts/no-widening.py), #397; and in
   DiluxOne/.github, for an issue a person accepted, within the lane's
   `constitution-merge` when it widens nothing and touches no
   `person-only` path, #1229, or, when it does, once a second review by
   another model does not block and finds the accepted issue asks for each
   control and widening, #1421: one it does not ask for goes back to the
   autopilot as a round, `widening not asked`, then is asked in words on
   the issue; an issue of a policy lane asks for `accepted` instead; and
   on the push to main whoever accepted it is told what it changed and how
   to undo it; the change never judges itself: it merges only on the
   check `Merge verdict` that
   [`merge-verdict.yml`](../.github/workflows/merge-verdict.yml) writes
   with dilux-gate's App from `main` with `main`'s scripts, the engine's
   rule and the second review inside, and until `main`'s ruleset requires
   it G7 waits, `decided from main`; when that verdict refuses for what a
   round fixes, `widening not asked` or `evidence missing`, its job `asks`
   says so on the board and asks for the round once per head while rounds
   are left, then, with the rounds spent, asks on the issue in words,
   #1738; what that verdict waits for is followed, #1749: a refusal with
   "accept asked" asks the issue once, a person's `accepted` then decides
   the verdict again at that head with no push, and a pass at a head the
   engine's own rule had stopped takes `needs-human` off and decides the
   merge again; one head has one second review in force, #1759: the
   verdict decides with the record already there, dilux-bot's or
   dilux-gate's alone, runs one only when there is none and publishes
   it whole, and keeps an earlier head's `yes` for an ask whose file and
   sealed issue did not change, while a new block still refuses), it adds no
   public surface of its kind (`surface.yml`) unless its issue is a Feature
   (escalation, #193; what cannot be told, in a repository `repos.yml` does
   not list or with several kinds, counts as surface; an unclassified
   repository, or a kind with no `surface.yml`, has none), it touches no
   security-sensitive code of its kind (`surface.yml` `sensitive`, #287:
   permissions, nonces, SQL, authentication, what runs commands or writes
   files, an escape taken out; any Type, whatever the review's risk; not
   knowing counts as touching), the review does
   not block and its description is true, risk and complexity are within the
   caps of the lane it was worked under (`human-issue` for an issue a person
   accepted, the lane's own for a lane's issue). For an issue a person
   accepted (`human-issue`, `delegated`, #1344) neither risk nor a path
   holds it, in any repository, but one of four reasons, named on its
   board with its file: **Security** (a `security` label on the issue or
   the pull request, or the review), **Access** (a workflow's permission,
   secret or trigger read from git by `scripts/no-widening.py`, and
   outside DiluxOne/.github what it reads as an autopilot's workflow patch,
   #1304: a changed step in a job that holds a secret or a write
   permission, an action of a new owner or not pinned to a commit, a file
   under `.github/workflows/` that is not a workflow; a sensitive
   entry about access, `access: true` in `surface.yml`, or the review),
   **Rules** (a `person-only` path in DiluxOne/.github; elsewhere the
   repository's policies, `.github/CODEOWNERS`, `.claude/**`, what its own
   file protects and a line of the `dx:org` block of `AGENTS.md`; or the
   review, for a rule for agents in the rest of `AGENTS.md` or in
   `CLAUDE.md`) and **No way back** (the review: data deleted, a change
   that cannot be undone). The review answers each in its record
   (`reasons`); an answer missing or `unsure` is a person's, and its `no`
   never cancels what git reads. Other security-sensitive code is the
   review's there, and a workflow that check finds clean merges with the
   rest. In a product (every adopted repository but DiluxOne/.github,
   #1391) a reason asks for evidence instead of a person: a **second
   review**, by another model that does not see the first one's answer
   (claude-review.yml's `second-review` job, which Dependabot's pull
   requests there get too, #1467, paid for only when a reason
   holds or the review is unsure), that does not block, and for Access
   and Security a test that an unauthorised user is refused, for No way
   back a test that runs the change on data and shows what is kept or
   restored, named in the Spec's tests (`- Access → <path>`) or by the
   second review, added by the pull request and run green by its
   required check; a `fix` or `feat` also needs "Test first" green. An
   Access the first review answers `yes` on a file of
   `.github/workflows/` asks no test when the second review answers for
   that file in its place (#2093): it does not block, and it finds the
   issue asks for each widening of that file it was asked about or read
   itself, at least one of them read from git by `scripts/no-widening.py`
   (#2092). Any other answer, or none, still asks the test, and so does a
   workflow in which git reads no widening it can name. When the product's
   code and a workflow both change access, the first review names the
   product's file (`review-profiles/general.md`), which keeps its test. A
   review's risk or complexity above its lane's `merge` caps asks the
   same evidence there, in any lane (`dependabot-red` among them), never
   a person's merge (#1496): a second review that does not block and the
   tests green; within its caps nothing is asked, and in
   DiluxOne/.github a cap not met stays a person's, as does a protected
   path's `constitution-merge` cap not met, in a product too. What
   is missing is a fix round that names it; once the rounds are spent,
   the issue says which evidence is missing, with questions answered in
   words. An Access is a check lost (removed or loosened) or a grant, not
   a check added (`when: lost`), or a REST route whose
   `permission_callback` lets anyone in. The engine's controls there
   (`.github/autonomy.yml`, `.github/review-policy.yml`,
   `.github/CODEOWNERS`, `.claude/**`, the `dx:org` block of `AGENTS.md`
   and a workflow that widens a permission, a secret or a trigger) take
   #1421's path (#1544): each is an ask of the second review, which must
   find the accepted issue asks for it; with no second review at the
   head it runs (`second review missing`), one not asked goes back as a
   round (`widening not asked`) and then is asked in words on the issue,
   and nobody is asked for a merge. G7 reads the product's policy at the
   base, with the central scripts, and a control merges only within the
   lane's own caps there; a `security` label keeps it a person's. A Spec
   that no longer matches its seal goes through G3 again (`respec`, also
   with `needs-human`: the edit is the person's answer) and is
   sealed again only when everyone who edited the issue since the bot
   wrote it decides there (`who-decides`); else the issue says who, and a
   verdict an older policy gave is decided again by the hourly sweep.
   Then the review, an agent that
   did not write the code, found every acceptance criterion of the issue met
   at this head (G6, #193: the brief carries them, its record keeps the
   verdict), the Spec is complete and every criterion's test is a test
   file the pull request adds or changes (but for a criterion the sealed
   Spec marks as existing behaviour on its own tests line, `- C1 → <test>
   (existing behaviour)`, #1639: its test, kept unchanged at the head, is
   met when a required check that runs it concluded success there, the
   check its `test-first:` entry names in `check:`, never "Test first",
   which runs only the files the pull request changes; the
   mark is read from the issue's Spec alone, never from the pull request,
   and a criterion of new or changed behaviour never carries it); for a
   reproduced bug, the
   reproduction test is in it with the SHA-256 the PRD sealed (the test that
   failed before; the autopilot ran it only in the sandbox, where it must
   pass before the pull request is ready, and the pull request's own checks
   run it too); its merge decision is written to the receipts (#804). While the review blocks,
   or a gate of the pipeline fails or the review ends without a verdict
   (#741: a round from the failed jobs' log; a gate its time limit
   cancelled counts as failed, #1286, while one a newer commit's run or a
   person cancelled starts nothing; a check of the repository's own that
   passes at the head of the default branch and fails on no error of the
   runner or missing tool counts too, #1318: `autopilot.py own-fix` takes
   it on the board once per head and asks for the continue, and the same
   failure after that round waits on the maintainer), the autopilot fixes and
   pushes, up to five rounds, then hands it to a
   person (`needs-human`). Every comment that hands it over quotes the log
   line that caused it (`> Log:`, the failed job's first error line, or
   the one the engine printed for the stop) and names one action
   (`**Next:**`), #1062. A job of the autopilot's run that the
   infrastructure failed is re-run first, twice at most, by the hourly
   sweep. So is one whose Spec step reached its time limit, read only from
   the runner's own line in that job's log, and a person who gets it past
   the re-runs and the retries is told that the Spec's step ran out of its
   time (#2095). A round GitHub's network kept from starting (its checkout could
   not reach github.com, so the agent never ran) is re-run once, and its
   run does not count towards the cap; a second such failure gets
   `needs-human` with a stop that names the network, not the agent
   (#1329). A check of the repository's own whose log shows the runner's
   network or a registry failing (a clone cut short, a host that does not
   resolve, a rate limit), or GitHub's transient error, runs again first,
   twice at most, with no round spent (#1345). A round that ends without
   a result starts another one from its log, up to two in a row within
   the runs and rounds, before a person gets it with what each round
   tried (#1345). Those two are counted from the pull request's own
   comments as well as its board, the higher count: an unfinished draft's
   or a pre-pr round's end between them does not start the count again,
   only an end that went to a person does, and the third end says that two
   retries were already made (#1486 C3). Every fetch from github.com in a workflow is tried 5 times,
   10 to 80 seconds apart, before it fails, and a job whose central
   scripts could not be fetched says so. A review that says the description does not
   match starts a round too (#924): the autopilot rewrites its own
   description's What changes, How I tested it and `Test:` lines
   (`autopilot.py describe`), and supersedes a Decisions line of its own
   that a later round made false (`autopilot.py supersede`, #1324: struck
   through, with a pointer to the new line), never `Closes`, the criteria,
   their ticks or the Credits, and a `Behaviour:` line the rewrite leaves
   out is put back (#2043); the new body is set before the round's commits are pushed,
   and a round with no commit adds `review:full`, so the review reads the
   new description in full. In a product no pipeline run follows an edited
   description, so the hourly sweep runs the head's last one again, once
   per review asked for (`rereview_ran` on the board, #1595; never before the latest release's
   review reads the description live; the review's own red check does not
   hold it, nor does code scanning's, and any other red check does, #1920), and the
   review reads the description as it is then. When no pipeline round runs for it, the merge
   decision writes the mismatch on the board (`description_mismatch_head`,
   #1318), which waits on the autopilot's round instead of a person's
   merge, and a continue runs it (`autopilot.py describe-fix`), under the
   same rounds. The merge decision (G7) does the same for every finding a
   round can fix (#1345: a criterion the review does not find met, a
   description that does not match, a criterion's test no required check
   runs, which the round is told with the checks there are), once per head
   (`autopilot.py refusal-fix`), and a round that ends with nothing pushed
   has run too (#2081: another round started since the ask, and it is
   over): the same refusal at that head is a person's, or a stop with its
   questions, never a round still to come. The board then names the refusal
   and waits on the maintainer (#2080, `waiting.py` `standing_refusal`), also
   when the head's only red checks are `Merge verdict` or ones the refusal
   names: it asks for an answer in words on the pull request, which starts
   the next round while one is left, or to take it over or close it, never
   for a merge (for a description that does not match, to correct it or take
   it over). A description edited after the review
   asks for a full review of it, once per change (`autopilot.py
   rereview`: `review:full`, then the body written back with a hidden
   mark toggled, so the edit's review reads the new text). The rounds spent, it is a person's merge. Its prompt reaches the agent as a file the
   action is pointed at, and carries only the comments of those who decide
   since its last end, within 64 KiB. A sync run's pull request (lane `org-sync`)
   merges by policy too ([`scripts/autonomy.py`](../scripts/autonomy.py)
   `lane-merge`) when the lane accepts its issue and every file it changes
   is what the commit of this repository the issue names holds (CODEOWNERS
   as `repos.yml` has it, only the `dx:org` block of `AGENTS.md`, each
   caller job a template's but the repository's own inputs), the review
   does not block and its description is true, within the lane's caps; a
   job that changes its permissions or the secrets it passes, a new one
   too, is high risk and waits for a person. Before that decision the lane's
   verdict on its issue is read again (`autonomy.py lane-settle`, #1532): an
   issue the lane accepts now is accepted on the receipts, so no maintainer
   is asked for it, and a compare that cannot be read writes nothing and is
   never said "not merged". Dependabot's pull request of a product (#1467,
   any repository but DiluxOne/.github) is decided on evidence as well
   (`autopilot.py dependabot-decide`), whatever the policy floor and the
   risk: a minor or patch update merges once its required checks are green,
   when the review does not block and its description is true, and when
   each reason that holds (Security, Access, Rules, No way back) has the
   evidence a product asks, the second review first. The update type is read
   from Dependabot's own commits, each signed by GitHub, on a branch only
   Dependabot pushed to, never from the title or the description. When such a
   commit names a Composer dependency's new version and no update type (#1943),
   the type is that version against the one the requirement starts at in
   `composer.json` at the base commit, never at the pull request's head
   (`^7.53.0` to 7.54.0 is a minor, `^6.20` to 7.4.0 a major; inside `0.x`
   the numbers are read the same way, #2038: `^0.4.0` to 0.5.0 is a minor,
   `^0.0.3` to 0.0.4 a patch and `^0.9.0` to 1.0.0 a major); only one plain
   `^`, `~` or exact version is compared, and anything else (a range, `||`, a
   wildcard, a branch, a stability suffix, a package the manifest does not name
   once) stays a type that cannot be read. When it names an npm dependency
   only the lock holds (`dependency-type: indirect`) and no update type
   (#1963), and the pull request changes nothing but `package-lock.json` and
   `package.json` files, the type is the new version against the one
   installed in the changed `package-lock.json` files at the base commit
   (11.0.12 to 11.0.31 is a patch, 10.2.0 to 11.0.31 a major). Copies of it at
   two different versions, a lock that cannot be read or has no `packages`
   (lockfileVersion 1), a dependency it does not hold, a version that is not
   `X.Y.Z` (a prerelease too) and an installed version that is not below the
   new one stay a type that cannot be read, and the reason names the
   dependency. A person merges a major version (one in a
   group is enough), a type that cannot be read, a commit or a push
   that is not Dependabot's, a change to a workflow, `.github/autonomy.yml`,
   `.github/review-policy.yml` or the `dx:org` block of `AGENTS.md`, and
   one whose evidence is missing, since nothing is pushed to its branch;
   the board says which. A red one is still the `dependabot-red` lane's.
   Any other pull request: a human, with [`scripts/squash-merge.sh`](../scripts/squash-merge.sh)
   `<owner/repo> <number>` (description verbatim, then the credits' trailers: the Credits block's people and the commits' human co-authors, never a model or a bot, `scripts/credits.py`), or
   GitHub's auto-merge when the floor is low, the verdict is low risk and low
   complexity, nothing blocks, the author is trusted and the policy says
   `auto-merge: true`.

4. **Release.** Merging publishes nothing by itself. A person opens the
   issue "Release X.Y.Z" (the Release form), or closes the milestone
   `X.Y.Z` and dilux-bot opens it on the next daily run
   ([`scripts/milestones.py`](../scripts/milestones.py), #192), and a
   person accepts it. A milestone whose issues are all closed opens it too;
   with `planned-release: auto` and a milestone created by an administrator
   or maintainer, the plan is the acceptance (#247). That opens the
   release pull request (the `Unreleased.` hold removed, the version
   markers set: the command the kind names), which goes through steps 1 to
   3 and closes the issue. It merges on its own when proved (#247): its
   issue is accepted, it is dilux-bot's single commit, and its tree is
   exactly what that command makes of its base; otherwise a person merges it. When it merges, the release workflow publishes
   only if that issue was accepted last by a person, not a bot, with the
   admin or maintain role on the repository (triage or write is not
   enough), and its title still names the version the labels give
   ([`scripts/release-issue.py`](../scripts/release-issue.py) `verify`,
   [`scripts/release-gate.py`](../scripts/release-gate.py)). The bot opens
   a release issue only for a milestone a person closed, and no policy
   accepts one.

5. **After the merge (G8).** When a merged pull request turns the default
   branch red, it is reverted
   ([`revert-on-red.yml`](../.github/workflows/revert-on-red.yml), every 15
   minutes over every repository, [`scripts/revert.py`](../scripts/revert.py)).
   It reads where the red began: the first run of a workflow on the default
   branch that failed after a green one, on the merge commit of a pull
   request whose head passed the same jobs. Its failed jobs run again once:
   green, and the run says it was flaky and nothing is reverted; red again
   with a failed job's log that shows the infrastructure (a registry's rate
   limit or refusal, a runner lost, #1272; a timeout or a 5xx line is not
   enough, a test can print one), and nothing is reverted: the failed jobs
   run again on a later sweep, and after the last re-run allowed the report
   names the run and the line for a person; red again otherwise, and
   dilux-bot opens a Bug issue linking the merge, the failing run and the
   original pull request, a pull request `revert: <original title>` that
   closes it, labels the original `reverted` and comments on its issues,
   which stay closed while the revert is only proposed, so nothing that
   depends on them waits (#1381). Once the revert merges, they reopen (the
   cause is theirs to fix); once it is closed without merging, its Bug
   issue closes as not planned, `reverted` comes off the original, and the
   same merge is not proposed again. The revert goes through the same checks and
   review; it merges on its own only within the `platform` lane of
   [`policy/autonomy.yml`](../policy/autonomy.yml) (its repositories and
   caps, no protected path), and otherwise its issue says why it waits and
   "Approve and merge" with its URL. A red that was there before the merge,
   a job that never ran on the pull request, a revert's own merge, or
   `DX_AUTOPILOT=off`: nothing is reverted, and the run says why.

Mention `@dilux-bot` in a review thread or in the conversation and Claude
answers there; it resolves its own thread when the point is settled. An
answer in the conversation can settle any of the review's findings, one
raised inline included: the reply records it, resolves that finding's thread
and, when the review blocked, runs it again on the same head (#871). The
decision of someone `who-decides` allows to keep a finding as it is, or to
settle it outside the code, settles it whether or not the bot agrees; the bot
may say in its reply why it disagrees (#912).

The description's Credits block names who proposed what the change uses
(CONTRIBUTING.md, "Who signs what"); the merge writes them as the commit's
`Co-authored-by`, `Suggested-by` and `Reported-by` trailers. A maintainer
corrects it with `/coauthor @login` or `/uncoauthor @login` in the
conversation; the bot edits the block and says what changed.

Nothing runs twice for one change. An edit of the title or the description
re-runs only the conventions, the review (free on a commit it already
read; on one it has not, it waits while an older run's review of that
commit is running and reuses its verdict, and with none running, the
push's review skipped on a draft or cancelled, it reviews the commit
itself, #832) and the auto-merge decision, never the suites. A push to `main` runs
the slow suites only when it must: the job verifies that the commit is the
squash merge of a pull request of this repository, that its tree is the
one that pull request's checks ran on and that every check there passed;
any doubt runs everything. A pull request whose base branch changed after
its last push fails the conventions on every edit until a push runs the
suites against the new base. The conventions read the title and the
labels as they are when they run (the title for its check and the
accepted-issue gate, #832), not as the event carried them, so a re-run sees the
`type:*` label the review set since; they compare the title's type with it
once the review has read the commit (the review App's last record names
it) or has reached its cap, so a push that changes the title waits for the
review's new reading instead of failing on the old label. An edit's review
runs in a concurrency group of its own: it cancels nothing and nothing
cancels it, since a cancelled run leaves a cancelled check that blocks the
merge. It spends nothing: on a commit the review read it reuses the
verdict, and on one its push's run is still reviewing it waits for that
verdict and reuses it, or fails when none comes. A run of a commit that
is no longer the head (a push seconds after the pull request opened)
reads the head first and reviews nothing, so it never cancels the head's
review, and its merge decision and fix round skip (#888). A pull request
and the merge queue's group run what the change can break (the specs its
paths map to, by the kind's convention or the repository's own map, its
reproduction tests and the smoke set; every suite when a path is mapped to
none; the syntax and unit tests on the oldest PHP checked and the newest);
the release's pull request and the nightly run run the whole regression, and
a nightly failure opens one `ci:weekly` issue and blocks nothing; the nightly run takes today's WordPress, every other run a plugin's on the organisation's fixed one (#1148) (#1146,
[`scripts/test-level.py`](../scripts/test-level.py)). The review, CodeQL,
the security gate, Plugin Check and "Test first" always run whole; *Run workflow* runs everything by hand, and its failure
is in the run alone.
