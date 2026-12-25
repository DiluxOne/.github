#!/usr/bin/env bash
# The accepted-issue gate: a pull request must close an issue a maintainer
# accepted. Its description closes it ("Closes #12", or a link under
# Development), and the issue is in the same repository, open, and carries
# the policy's label (`issue-gate.label`, "accepted"), added last by a person:
# a label a bot added does not count, so no automation (the triage reads
# untrusted issue text) can accept an issue. Only people with triage access or
# more can label an issue, so the label is a maintainer's decision.
# One exception (#564): a maintainer's own Bug, which the triage accepted
# with its writing: the bot's `accepted` stands when the issue's last seal
# says so, in its author's name, for the PRD it has now (receipts.py
# own-bug); the triage seals it so only after reading that author's
# maintain or admin role.
#
# The issue's Type (GitHub's own field, the organisation's issue types) must
# fit the pull request's: a feat or breaking pull request closes a Feature,
# a fix one a Bug. The issue forms set the Type; a maintainer corrects it
# when accepting. Any other pull request type (docs, refactor, test, ci,
# build, chore, perf, style, revert) may close any accepted issue. So an
# accepted bug report cannot carry a feature in.
#
# Bots (Dependabot, release pull requests) are exempt. With REQUIRED other
# than true, the gate is off and says so.
#
# GitHub reads "Closes #12" only in a pull request into the default branch.
# One into another branch links its issue by hand, under Development in the
# pull request's sidebar; the gate reads both.
#
# Environment: REQUIRED (true|false), LABEL, TITLE (the pull request's
# Conventional Commit title), AUTHOR_TYPE (User|Bot),
# GITHUB_REPOSITORY (owner/name), PR (the pull request's number), GH_TOKEN
# (issues: read and pull-requests: read), DX_BOT_APP (the App, else
# org.yml's, #568).
#
# A claimed bug the reproduction confirmed (#488) needs no acceptance: the
# claimant's own pull request, while the issue is still `claimed` by them
# (dilux-bot's dx-claim marker names the author), closes it when it carries the failing test dilux-bot
# handed them (its path and SHA-256 sealed in the App's dx-claim-test comment
# on the issue) unchanged at its head; the pipeline's tests make it pass. A
# changed or missing test fails the gate whatever else it closes. ISSUE_GATE_JSON, a file holding the
# GraphQL answer, replaces the call (the self-test uses it).
#
#   issue-gate.sh          check (exit 1 when no accepted issue is closed)
#   issue-gate.sh --test   self-test against fixtures
set -euo pipefail

# shellcheck disable=SC2016 # GraphQL variables, not shell ones.
QUERY='query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      number
      headRefName
      headRefOid
      baseRefOid
      author { login }
      closingIssuesReferences(first: 10) {
        totalCount
        nodes {
          number
          state
          body
          lastEditedAt
          authorAssociation
          author { login }
          repository { nameWithOwner }
          labels(first: 50) { nodes { name } }
          issueType { name }
          comments(last: 100) { nodes { author { login } body } }
          timelineItems(itemTypes: [LABELED_EVENT, UNLABELED_EVENT, PARENT_ISSUE_ADDED_EVENT], last: 100) {
            nodes {
              __typename
              ... on LabeledEvent { label { name } actor { __typename login } }
              ... on UnlabeledEvent { label { name } actor { __typename login } }
              ... on ParentIssueAddedEvent { createdAt }
            }
          }
          parent {
            number state stateReason repository { nameWithOwner }
            labels(first: 50) { nodes { name } }
            timelineItems(itemTypes: [LABELED_EVENT, UNLABELED_EVENT], last: 100) {
              nodes {
                __typename
                ... on LabeledEvent { label { name } actor { __typename login } }
                ... on UnlabeledEvent { label { name } actor { __typename login } }
              }
            }
          }
        }
      }
    }
  }
}'

# The issues the pull request closes, one line each: "<number> <verdict>",
# verdict one of ok, other-repo, closed, no-label, bot-label, wrong-type.
verdicts() {
  # shellcheck disable=SC2016 # jq variables, not shell ones.
  jq -r --arg repo "$GITHUB_REPOSITORY" --arg label "$LABEL" --argjson need "$(needed_types)" '
    (.data.repository.pullRequest.closingIssuesReferences.nodes // [])[]
    | . as $i
    | ([.timelineItems.nodes[]? | select(.label.name == $label)] | last) as $last
    | "\(.number) " + (
        if .repository.nameWithOwner != $repo then "other-repo"
        elif .state != "OPEN" then "closed"
        elif ([.labels.nodes[]?.name] | index($label)) == null then "no-label"
        elif $last == null or $last.__typename != "LabeledEvent" or $last.actor.__typename != "User" then "bot-label"
        elif ($need | length) > 0 and (($need | index($i.issueType.name // "")) == null) then "wrong-type"
        else "ok" end)' "$1"
}

# The issue Types the pull request's title needs, as a JSON array:
# ["Feature"] for a feature or a breaking change, ["Bug"] for a fix, [] for
# anything else.
needed_types() {
  local re='^([a-z]+)(\([^)]*\))?(!?): '
  if [[ "${TITLE:-}" =~ $re ]]; then
    if [ "${BASH_REMATCH[3]}" = '!' ] || [ "${BASH_REMATCH[1]}" = feat ]; then echo '["Feature"]'
    elif [ "${BASH_REMATCH[1]}" = fix ]; then echo '["Bug"]'
    else echo '[]'; fi
  else
    echo '[]'
  fi
}

# Issue $2's PRD against its last seal on the receipts branch: prints match,
# changed or unsealed (scripts/receipts.py); exits 1 when changed and 2 when
# the seal could not be read.
prd_seal() {
  local body
  body=$(mktemp)
  jq -r --argjson n "$2" '.data.repository.pullRequest.closingIssuesReferences.nodes[] | select(.number == $n) | .body // ""' "$1" > "$body"
  NUMBER=$2 BODY=$body python3 "$(dirname "${BASH_SOURCE[0]}")/receipts.py" verify-prd
  local rc=$?
  rm -f "$body"
  return "$rc"
}

# Whether issue $2 of the answer in $1 is a maintainer's own Bug the triage
# accepted with its writing (#564): its last seal on the receipts branch
# (which only dilux-bot writes) says so, names the issue's author, and its
# PRD is still the sealed one (scripts/receipts.py own-bug). The `accepted`
# a bot added then stands for the author's own.
own_bug() {
  local body author rc
  body=$(mktemp)
  jq -r --argjson n "$2" '.data.repository.pullRequest.closingIssuesReferences.nodes[] | select(.number == $n) | .body // ""' "$1" > "$body"
  author=$(jq -r --argjson n "$2" '.data.repository.pullRequest.closingIssuesReferences.nodes[] | select(.number == $n) | .author.login // ""' "$1")
  rc=0; NUMBER=$2 BODY=$body AUTHOR=$author python3 "$(dirname "${BASH_SOURCE[0]}")/receipts.py" own-bug >/dev/null 2>&1 || rc=$?
  rm -f "$body"
  return "$rc"
}

# Whether issue $2 of the answer in $1 has a Type the title allows.
type_fits() {
  jq -e --argjson n "$2" --argjson need "$(needed_types)" '.data.repository.pullRequest.closingIssuesReferences.nodes[] | select(.number == $n) | (.issueType.name // "") as $t | ($need | length) == 0 or (($need | index($t)) != null)' "$1" >/dev/null
}

# Whether a lane of the autonomy policy accepts issue $2 of the answer in $1
# (scripts/autonomy.py, policy/autonomy.yml): prints why, either way. Only an
# issue with a lane:<name> label, or a sub-issue (the delegated lane, #189),
# is asked; the rest are not a lane's. A sync
# lane (org-sync) judges the pull request too: its author, branch and files
# (LANE_PR).
lane_verdict() {
  local node pr
  node=$(mktemp); pr=$(mktemp)
  jq --argjson n "$2" '.data.repository.pullRequest.closingIssuesReferences.nodes[] | select(.number == $n)' "$1" > "$node"
  jq '.data.repository.pullRequest | {number, author, headRefName, headRefOid, baseRefOid}' "$1" > "$pr"
  if ! jq -e '([.labels.nodes[]?.name | select(startswith("lane:"))] | length > 0) or .parent != null' "$node" >/dev/null; then
    rm -f "$node" "$pr"; return 1
  fi
  LANE_ISSUE=$node LANE_PR=$pr LANE_SCOPE=pr python3 "$(dirname "${BASH_SOURCE[0]}")/autonomy.py" lane-accept 2>/dev/null
  local rc=$?
  rm -f "$node" "$pr"
  return "$rc"
}

# A claimed bug the reproduction confirmed (#488): the test it was handed,
# from the last dx-claim-test marker in a comment dilux-bot wrote on issue $2
# of the answer in $1 (JSON: test, sha256), or nothing. Only while the claim
# holds and is the pull request's author's: the issue still carries
# `claimed`, and dilux-bot's dx-claim marker (which a release strikes out)
# names the author. A marker in anyone else's comment is never read.
claim_test() {
  # shellcheck disable=SC2016 # jq variables, not shell ones.
  local app
  app=$(python3 "$(dirname "${BASH_SOURCE[0]}")/org.py" bot app || true)
  # No App, no marker of its: an empty slug would match any login.
  [ -n "$app" ] || return 0
  jq -c --argjson n "$2" --arg app "$app" '
    .data.repository.pullRequest as $pr
    | [$pr.closingIssuesReferences.nodes[] | select(.number == $n)] | first // empty
    | select(any(.labels.nodes[]?; .name == "claimed"))
    | [.comments.nodes[]? | select((.author.login // "") | test("^(app/)?" + $app + "(\\[bot\\])?$")) | .body // ""] as $bot
    | select(([$bot[] | capture("<!-- dx-claim (?<j>\\{.*?\\}) -->")? | .j | fromjson? | .login] | last) as $who
             | $who != null and $who == ($pr.author.login // ""))
    | [$bot[] | capture("<!-- dx-claim-test (?<j>\\{.*?\\}) -->")? | .j | fromjson? | select(.test and .sha256)] | last // empty' "$1"
}

# The SHA-256 of file $1 at the pull request's head ($2): from the checkout
# when the head is in it, else through the API; ISSUE_GATE_FILES (a
# directory) stands in for the head in the self-test.
head_sha256() {
  local blob
  blob=$(mktemp)
  if [ -n "${ISSUE_GATE_FILES:-}" ]; then
    cp "$ISSUE_GATE_FILES/$1" "$blob" 2>/dev/null || { rm -f "$blob"; return 0; }
  elif ! git cat-file blob "$2:$1" > "$blob" 2>/dev/null \
    && ! gh api "repos/$GITHUB_REPOSITORY/contents/$1?ref=$2" -H "Accept: application/vnd.github.raw" > "$blob" 2>/dev/null; then
    rm -f "$blob"; return 0
  fi
  sha256_of "$blob"
  rm -f "$blob"
}

# A file's SHA-256, with GNU's tool or the one a stock macOS has.
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -c1-64; else shasum -a 256 "$1" | cut -c1-64; fi
}

check() {
  REQUIRED=${REQUIRED:-true}
  LABEL=${LABEL:-accepted}
  AUTHOR_TYPE=${AUTHOR_TYPE:-User}
  if [ "$REQUIRED" != true ]; then
    echo "The accepted-issue gate is off for this repository."
    return 0
  fi
  if [ "$AUTHOR_TYPE" = Bot ]; then
    echo "A bot's pull request (Dependabot, a release) needs no issue."
    return 0
  fi
  local answer=${ISSUE_GATE_JSON:-}
  if [ -z "$answer" ]; then
    answer=$(mktemp)
    if ! gh api graphql -f query="$QUERY" -F owner="${GITHUB_REPOSITORY%%/*}" -F name="${GITHUB_REPOSITORY#*/}" -F number="$PR" > "$answer" 2>"$answer.err"; then
      echo "::error::Could not read the issues this pull request closes ($(head -c 300 "$answer.err")). The caller's conventions job needs issues: read and pull-requests: read."
      return 1
    fi
  fi
  if jq -e '.errors' "$answer" >/dev/null 2>&1; then
    echo "::error::Could not read the issues this pull request closes ($(jq -c '.errors' "$answer" | head -c 300)). The caller's conventions job needs issues: read and pull-requests: read."
    return 1
  fi
  local lines ok=0 n v total
  total=$(jq -r '.data.repository.pullRequest.closingIssuesReferences.totalCount // 0' "$answer")
  if [ "$total" -gt 10 ]; then
    echo "::error::This pull request closes $total issues; the gate reads at most 10. Split it, one pull request per accepted issue or a few."
    return 1
  fi
  lines=$(verdicts "$answer")
  local head ct test want got broken=0
  head=$(jq -r '.data.repository.pullRequest.headRefOid // ""' "$answer")
  while read -r n v; do
    [ -z "$n" ] && continue
    # A claimed bug the reproduction confirmed (#488): the person's pull
    # request carries the failing test it was handed, unchanged (its
    # SHA-256, as G7 checks the autopilot's), and the pipeline's tests make
    # it pass. That, not an acceptance, is what lets it close the report.
    ct=""
    case "$v" in ok|no-label|bot-label|wrong-type) ct=$(claim_test "$answer" "$n") ;; esac
    if [ -n "$ct" ]; then
      test=$(jq -r .test <<<"$ct"); want=$(jq -r .sha256 <<<"$ct")
      got=$(head_sha256 "$test" "$head")
      if [ "$got" != "$want" ]; then
        echo "#$n is a claimed bug: its reproduction test $test must be in this pull request unchanged (SHA-256 $want), and it is not (${got:-missing}). Start from the branch the bot named on the issue, and keep the test as it is."
        broken=1
      elif type_fits "$answer" "$n"; then
        echo "#$n is a claimed bug the reproduction confirmed, and this pull request carries its test $test unchanged; the tests make it pass."; ok=1
      else
        echo "#$n is a claimed bug, but its Type is not $(needed_types | jq -r '.[0]'), the kind this pull request's title says."
      fi
      continue
    fi
    case "$v" in
      ok)
        # Its PRD must still be the one sealed when it was accepted (#81):
        # an edit after acceptance needs a new acceptance.
        # Fails closed: a seal that cannot be read is not "never sealed".
        rc=0; seal=$(prd_seal "$answer" "$n") || rc=$?
        if [ "$rc" = 0 ]; then
          echo "#$n is accepted (PRD: $seal)."; ok=1
        elif [ "$rc" = 1 ]; then
          echo "#$n's PRD changed after it was accepted; a maintainer accepts it again (remove and add \"$LABEL\") to seal the new text."
        else
          echo "#$n's sealed PRD could not be read ($seal); re-run this check."
        fi ;;
      other-repo) echo "#$n is in another repository; the issue must be in this one." ;;
      closed) echo "#$n is closed; the issue must be open." ;;
      bot-label|no-label)
        if [ "$v" = bot-label ] && own_bug "$answer" "$n"; then
          if type_fits "$answer" "$n"; then
            echo "#$n is its author's own Bug, a maintainer's, accepted with its writing (#564; PRD: match)."; ok=1
          else
            echo "#$n is its author's own Bug, accepted with its writing, but its Type is not $(needed_types | jq -r '.[0]'), the kind this pull request's title says."
          fi
        elif why=$(lane_verdict "$answer" "$n"); then
          if type_fits "$answer" "$n"; then
            echo "#$n is $why."; ok=1
          else
            echo "#$n is $why, but its Type is not $(needed_types | jq -r '.[0]'), the kind this pull request's title says."
          fi
        elif [ "$v" = no-label ]; then
          echo "#$n has no \"$LABEL\" label yet: a maintainer has not accepted it.${why:+ No lane accepts it either: $why.}"
        else
          echo "#$n got its \"$LABEL\" label from a bot; only a person accepts an issue.${why:+ No lane accepts it either: $why.}"
        fi ;;
      wrong-type) echo "#$n's Type is not $(needed_types | jq -r '.[0]'), the kind this pull request's title says; it needs an issue of its own kind (or a maintainer changes the issue's Type)." ;;
    esac
  done <<< "$lines"
  if [ "$broken" -eq 1 ]; then
    echo "::error::A claimed bug's reproduction test is changed or missing: the pull request merges only with it unchanged and passing (#488)."
    return 1
  fi
  if [ "$ok" -eq 1 ]; then
    echo "Accepted issue: OK."
    return 0
  fi
  [ -n "$lines" ] || echo "This pull request closes no issue."
  echo "::error::Every pull request closes an issue a maintainer accepted (label \"$LABEL\"). Open an issue (or find one), wait until it is accepted, and write \"Closes #<number>\" in the description (into a branch other than the default, link it under Development instead); once it is accepted, push, or re-run this check (a repository whose issues.yml calls issue-accepted.yml re-runs it on its own). See CONTRIBUTING.md, \"Start from an issue\"."
  return 1
}

if [ "${1:-}" = "--test" ]; then
  fail=0
  repo=DiluxOne/example
  # One closing issue: number, repository, state, its labels (comma-separated),
  # its label events ("type:label:actor-type" separated by commas) and its
  # Type (empty for none).
  issue() {
    local labels events type=${6:-}
    labels=$(tr ',' '\n' <<<"$4" | jq -R 'select(length > 0) | {name: .}' | jq -s '{nodes: .}')
    events=$(tr ',' '\n' <<<"$5" | jq -R 'select(length > 0) | split(":") | {__typename: .[0], label: {name: .[1]}, actor: {__typename: .[2], login: "x"}}' | jq -s '{nodes: .}')
    jq -n --argjson n "$1" --arg r "$2" --arg s "$3" --argjson l "$labels" --argjson e "$events" --arg t "$type" '{number: $n, state: $s, repository: {nameWithOwner: $r}, labels: $l, issueType: (if $t == "" then null else {name: $t} end), timelineItems: $e}'
  }
  answer() { jq -s '{data: {repository: {pullRequest: {closingIssuesReferences: {nodes: .}}}}}'; }
  export RECEIPTS_FIXTURE=${RECEIPTS_FIXTURE:-$(mktemp -d)}
  case_() {
    local name=$1 want=$2 file got
    file=$(mktemp); cat > "$file"
    ( REQUIRED=${REQ:-true} LABEL=accepted TITLE=${T:-"docs: a thing"} AUTHOR_TYPE=${WHO:-User} GITHUB_REPOSITORY=$repo PR=1 ISSUE_GATE_JSON=$file check >/dev/null 2>&1 ) && got=0 || got=1
    rm -f "$file"
    if [ "$got" = "$want" ]; then echo "ok   $name"; else echo "FAIL $name (want $want, got $got)"; return 1; fi
  }
  issue 12 "$repo" OPEN accepted,bug LabeledEvent:accepted:User | answer | case_ "passes: an open issue a person accepted" 0 || fail=1
  issue 12 "$repo" OPEN bug "" | answer | case_ "fails: an issue nobody accepted" 1 || fail=1
  echo '{"data":{"repository":{"pullRequest":{"closingIssuesReferences":{"nodes":[]}}}}}' | case_ "fails: no closing issue" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:Bot | answer | case_ "fails: a bot added the label" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:Bot,UnlabeledEvent:accepted:User,LabeledEvent:accepted:User | answer | case_ "passes: a person added it again after a bot" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User,UnlabeledEvent:accepted:User,LabeledEvent:accepted:Bot | answer | case_ "fails: the last to add it was a bot" 1 || fail=1
  issue 12 "$repo" OPEN accepted "" | answer | case_ "fails: the label with no event to say who added it" 1 || fail=1
  issue 12 "$repo" CLOSED accepted LabeledEvent:accepted:User | answer | case_ "fails: a closed issue" 1 || fail=1
  issue 12 "Other/repo" OPEN accepted LabeledEvent:accepted:User | answer | case_ "fails: an issue in another repository" 1 || fail=1
  { issue 3 "$repo" OPEN bug ""; issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User; } | answer | case_ "passes: one accepted among several" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:approved:User,LabeledEvent:accepted:Bot | answer | case_ "fails: a person's event for another label does not count" 1 || fail=1
  echo '{"errors":[{"message":"Resource not accessible by integration"}]}' | case_ "fails: an answer that is an error" 1 || fail=1
  # C2 (#564): a maintainer's own Bug, accepted by the triage with its writing.
  own_prd='### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\n- Nothing.\n\n### Acceptance criteria\n\n- C1: Given a page, when it loads, then it does not break.\n\n### Criticality\n\nNormal\n'
  own_body=$(mktemp); printf "$own_prd" > "$own_body"
  NUMBER=40 BODY=$own_body ACCEPTED_BY=boss ACCEPTED_HOW=own-bug python3 "$(dirname "${BASH_SOURCE[0]}")/receipts.py" seal-prd >/dev/null
  NUMBER=41 BODY=$own_body ACCEPTED_BY=boss python3 "$(dirname "${BASH_SOURCE[0]}")/receipts.py" seal-prd >/dev/null
  own_issue() { issue "$1" "$repo" OPEN accepted LabeledEvent:accepted:Bot Bug | jq --arg b "$(cat "${3:-$own_body}")" --arg who "${2:-boss}" '. + {body: $b, author: {login: $who}}'; }
  own_issue 40 | answer | T="fix(x): a thing" case_ "C2 passes: a maintainer's own Bug the triage accepted and sealed in their name" 0 || fail=1
  own_issue 40 alice | answer | T="fix(x): a thing" case_ "C2 fails: the seal names someone else than the issue's author" 1 || fail=1
  own_issue 41 | answer | T="fix(x): a thing" case_ "C2 fails: a bot's label on an issue a person's seal accepted" 1 || fail=1
  edited=$(mktemp); printf "${own_prd/breaks/works}" > "$edited"
  own_issue 40 boss "$edited" | answer | T="fix(x): a thing" case_ "C2 fails: its PRD edited after the seal" 1 || fail=1
  own_issue 40 | answer | T="feat(x): a thing" case_ "C2 fails: its Type is still checked" 1 || fail=1
  rm -f "$own_body" "$edited"
  echo '{"data":{"repository":{"pullRequest":{"closingIssuesReferences":{"totalCount":11,"nodes":[]}}}}}' | case_ "fails: more closing issues than it reads" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Feature | answer | T="feat(x): a thing" case_ "passes: a feature closing a Feature" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Bug | answer | T="feat(x): a thing" case_ "fails: a feature closing a Bug" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User | answer | T="feat: a thing" case_ "fails: a feature closing an issue with no Type" 1 || fail=1
  issue 12 "$repo" OPEN accepted,type:feat LabeledEvent:accepted:User | answer | T="feat: a thing" case_ "fails: a type:feat label is not the Type" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Bug | answer | T="fix!: a thing" case_ "fails: a breaking fix needs a Feature" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Feature | answer | T="refactor!: a thing" case_ "passes: a breaking change closing a Feature" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Bug | answer | T="fix(x): a thing" case_ "passes: a fix closing a Bug" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Feature | answer | T="fix(x): a thing" case_ "fails: a fix closing a Feature" 1 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Task | answer | T="test(x): a thing" case_ "passes: tests may close any accepted issue" 0 || fail=1
  issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User | answer | T="docs(x): a thing" case_ "passes: docs may close an issue with no Type" 0 || fail=1
  { issue 3 "$repo" OPEN accepted LabeledEvent:accepted:User Bug; issue 12 "$repo" OPEN accepted LabeledEvent:accepted:User Feature; } | answer | T="feat: a thing" case_ "passes: one fitting issue among several" 0 || fail=1
  # A lane's issue: opened by dilux-bot from the lane's workflow, no accepted label.
  lane_issue() {
    jq -n --arg r "$repo" --arg u "https://github.com/$repo/actions/runs/42" --arg who "${1:-dilux-bot}" '{number: 12, state: "OPEN", repository: {nameWithOwner: $r}, author: {login: $who}, body: ("<!-- dx-lane: bugfix-reproduced run: " + $u + " -->"), labels: {nodes: [{name: "lane:bugfix-reproduced"}]}, issueType: {name: "Bug"}, timelineItems: {nodes: [{__typename: "LabeledEvent", label: {name: "lane:bugfix-reproduced"}, actor: {__typename: "Bot", login: "dilux-bot"}}]}}'
  }
  runfile=$(mktemp); echo '{"id": 42, "path": ".github/workflows/issues.yml", "referenced_workflows": [{"path": "DiluxOne/.github/.github/workflows/issue-repro.yml@refs/tags/v5"}]}' > "$runfile"
  lane_issue | answer | LANE_RUN=$runfile T="fix(x): a thing" case_ "passes: a lane accepts an issue nobody labelled" 0 || fail=1
  lane_issue someone | answer | LANE_RUN=$runfile T="fix(x): a thing" case_ "fails: a lane's issue a person opened" 1 || fail=1
  lane_issue | answer | DX_AUTOPILOT=off LANE_RUN=$runfile T="fix(x): a thing" case_ "fails: a lane's issue with the autopilot off" 1 || fail=1
  lane_issue | answer | LANE_RUN=$runfile T="feat(x): a thing" case_ "fails: a feature closing a lane's Bug" 1 || fail=1
  lane_issue | jq '.labels.nodes += [{name: "accepted"}] | .timelineItems.nodes += [{__typename: "LabeledEvent", label: {name: "accepted"}, actor: {__typename: "Bot", login: "dilux-bot"}}]' | answer | LANE_RUN=$runfile T="fix(x): a thing" case_ "passes: a lane's issue whose accepted label a bot added" 0 || fail=1
  rm -f "$runfile"
  # A sub-issue of an issue a person accepted (the delegated lane, #189).
  sub_issue() {
    jq -n --arg r "$repo" --arg who "${1:-User}" --arg assoc "${2:-MEMBER}" --arg state "${3:-OPEN}" --arg reason "${4:-}" '{number: 12, state: "OPEN", repository: {nameWithOwner: $r}, author: {login: "someone"}, authorAssociation: $assoc, body: "Carry it out here.", lastEditedAt: null, labels: {nodes: []}, issueType: {name: "Task"}, timelineItems: {nodes: [{__typename: "ParentIssueAddedEvent", createdAt: "2026-10-16T10:00:00Z"}]}, parent: {number: 189, state: $state, stateReason: (if $reason == "" then null else $reason end), repository: {nameWithOwner: "DiluxOne/.github"}, labels: {nodes: [{name: "accepted"}]}, timelineItems: {nodes: [{__typename: "LabeledEvent", label: {name: "accepted"}, actor: {__typename: $who, login: "soydiloreto"}}]}}}'
  }
  # The sub-issue is in another repository than its parent's, so whether the
  # parent's acceptor decides here is read too (deciders.py, #1369 C3): its
  # fixture stands in for GitHub.
  decides=$(mktemp); echo '{"roles": {"soydiloreto": "admin"}, "codeowners": null, "files": []}' > "$decides"
  refuses=$(mktemp); echo '{"roles": {"soydiloreto": "read"}, "codeowners": null, "files": []}' > "$refuses"
  sub_issue | answer | DECIDERS_FIXTURE=$decides T="chore(x): carry it out" case_ "passes: a member's sub-issue of a person's accepted issue (#189)" 0 || fail=1
  sub_issue Bot | answer | DECIDERS_FIXTURE=$decides T="chore(x): carry it out" case_ "fails: a sub-issue whose parent a bot accepted" 1 || fail=1
  sub_issue User CONTRIBUTOR | answer | DECIDERS_FIXTURE=$decides T="chore(x): carry it out" case_ "fails: a sub-issue from outside the organisation" 1 || fail=1
  sub_issue User MEMBER CLOSED COMPLETED | answer | DECIDERS_FIXTURE=$decides T="chore(x): carry it out" case_ "passes: a sub-issue whose parent was closed as completed (#572)" 0 || fail=1
  sub_issue User MEMBER CLOSED NOT_PLANNED | answer | DECIDERS_FIXTURE=$decides T="chore(x): carry it out" case_ "fails: a sub-issue whose parent was closed as not planned (#572)" 1 || fail=1
  sub_issue | answer | DECIDERS_FIXTURE=$refuses T="chore(x): carry it out" case_ "fails: a sub-issue whose parent's acceptor does not decide here (#1369)" 1 || fail=1
  rm -f "$decides" "$refuses"
  # The fixtures above are built by hand: the live query must read what
  # delegated_accepts() reads of the parent, stateReason included (#572).
  if printf '%s' "$QUERY" | grep -A1 'parent {' | grep -qw stateReason; then
    echo "ok   the query reads the parent's stateReason (#572)"
  else
    echo "FAIL the query reads the parent's stateReason (#572)"; fail=1
  fi
  # A sync run's issue (lane org-sync, #155): opened and labelled by a person
  # the lane names, its marker naming a merged commit and the run's files.
  sync_dir=$(mktemp -d)
  sha=0123456789abcdef0123456789abcdef01234567
  echo '{"merged": true}' > "$sync_dir/org.json"
  printf '%s\n' '{"files": [{"status": "modified", "path": ".github/CODEOWNERS"}], "head": {".github/CODEOWNERS": "* @soydiloreto\n"}, "base": {}}' > "$sync_dir/change.json"
  jq '.files += [{"status": "added", "path": "README.md"}] | .head["README.md"] = "x\n"' "$sync_dir/change.json" > "$sync_dir/wider.json"
  marker=$(python3 -c 'import importlib.util,sys; s=importlib.util.spec_from_file_location("a", sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(m.sync_marker("org-sync", sys.argv[2], "files", sys.argv[3], {".github/CODEOWNERS": "* @soydiloreto\n"}))' "$(dirname "${BASH_SOURCE[0]}")/autonomy.py" "$repo" "$sha")
  sync_issue() {
    jq -n --arg r "$repo" --arg b "$marker" --arg who "${1:-soydiloreto}" '{number: 31, state: "OPEN", repository: {nameWithOwner: $r}, author: {login: $who}, body: $b, lastEditedAt: null, labels: {nodes: [{name: "lane:org-sync"}]}, issueType: {name: "Task"}, timelineItems: {nodes: [{__typename: "LabeledEvent", label: {name: "lane:org-sync"}, actor: {__typename: "User", login: $who}}]}}'
  }
  sync_answer() { jq -s --arg b "${1:-chore/31-org-shared-files}" '{data: {repository: {pullRequest: {number: 32, headRefName: $b, headRefOid: "h", baseRefOid: "b", author: {login: "soydiloreto"}, closingIssuesReferences: {nodes: .}}}}}'; }
  sync_issue | sync_answer | LANE_ORG=$sync_dir/org.json LANE_CHANGE=$sync_dir/change.json T="chore: keep the shared files in step" case_ "passes: a sync run's issue and its pull request (org-sync)" 0 || fail=1
  sync_issue someone | sync_answer | LANE_ORG=$sync_dir/org.json LANE_CHANGE=$sync_dir/change.json T="chore: keep the shared files in step" case_ "fails: a sync issue someone the lane does not name opened" 1 || fail=1
  sync_issue | sync_answer chore/31-mine | LANE_ORG=$sync_dir/org.json LANE_CHANGE=$sync_dir/change.json T="chore: keep the shared files in step" case_ "fails: a sync issue's pull request from another branch" 1 || fail=1
  sync_issue | sync_answer | LANE_ORG=$sync_dir/org.json LANE_CHANGE=$sync_dir/wider.json T="chore: keep the shared files in step" case_ "fails: a sync pull request that changes a file outside the sync's set" 1 || fail=1
  rm -rf "$sync_dir"
  # Sealed PRDs (scripts/receipts.py): a fixture directory stands in for the branch.
  sealdir=$(mktemp -d); mkdir -p "$sealdir/issues/12"
  body_with() { jq -n --arg r "$repo" --arg b "$1" '{number: 12, state: "OPEN", repository: {nameWithOwner: $r}, body: $b, labels: {nodes: [{name: "accepted"}]}, issueType: {name: "Task"}, timelineItems: {nodes: [{__typename: "LabeledEvent", label: {name: "accepted"}, actor: {__typename: "User", login: "x"}}]}}'; }
  prd=$'### Problem\n\nx\n\n### Scope\n\n- y\n\n### Out of scope\n\n- z\n\n### Acceptance criteria\n\n- C1: Given a, when b, then c.\n\n### Criticality\n\nNormal'
  printf '%s' "$prd" > "$sealdir/body"
  NUMBER=12 BODY="$sealdir/body" RECEIPTS_FIXTURE=$sealdir python3 "$(dirname "${BASH_SOURCE[0]}")/receipts.py" seal-prd >/dev/null
  body_with "$prd" | answer | RECEIPTS_FIXTURE=$sealdir T="chore: a thing" case_ "passes: the PRD is the one sealed" 0 || fail=1
  body_with "${prd/then c/then d}" | answer | RECEIPTS_FIXTURE=$sealdir T="chore: a thing" case_ "fails: the PRD changed after it was sealed" 1 || fail=1
  mkdir -p "$sealdir/issues/13"; echo '{not json' > "$sealdir/issues/13/prd-x.json"
  body_with "$prd" | jq '.number = 13' | answer | RECEIPTS_FIXTURE=$sealdir T="chore: a thing" case_ "fails: a seal that cannot be read (fails closed)" 1 || fail=1
  rm -rf "$sealdir"
  # A claimed bug the reproduction confirmed (#488, C8): the test it was
  # handed, sealed by dilux-bot on the issue, unchanged at the head.
  files=$(mktemp -d); mkdir -p "$files/tests/Unit/Repro"
  printf 'failing test\n' > "$files/tests/Unit/Repro/Issue12Test.php"
  sum=$(sha256_of "$files/tests/Unit/Repro/Issue12Test.php")
  # claimed [who wrote the test marker] [labels] [the claim's comment]
  held='**Claimed by @ana** <!-- dx-claim {"login": "ana"} -->'
  claimed() {
    issue 12 "$repo" OPEN "${2:-bug:confirmed,claimed}" "" Bug \
      | jq --arg who "${1:-dilux-bot[bot]}" --arg m "<!-- dx-claim-test {\"sha256\": \"$sum\", \"test\": \"tests/Unit/Repro/Issue12Test.php\"} -->" \
           --arg state "${3-$held}" \
           '.comments = {nodes: [{author: {login: "dilux-bot[bot]"}, body: $state}, {author: {login: $who}, body: ("The bug is yours.\n\n" + $m)}]}'
  }
  # The answer, with the pull request's author (ana, the claimant, by default).
  by() { answer | jq --arg a "${1:-ana}" '.data.repository.pullRequest.author = {login: $a}'; }
  claimed | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 passes: the claimant's pull request with its test unchanged" 0 || fail=1
  claimed | by bob | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: the test unchanged in someone else's pull request (not the claimant)" 1 || fail=1
  claimed dilux-bot[bot] bug:confirmed "~~Claimed~~: released on 2026-11-11." | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: a released claim (no \`claimed\`, its marker struck out)" 1 || fail=1
  claimed dilux-bot[bot] bug:confirmed | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: the \`claimed\` label taken off" 1 || fail=1
  claimed | jq '.comments.nodes[0].author.login = "ana"' | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: a claim's marker a person wrote is not the bot's" 1 || fail=1
  printf 'made to pass\n' > "$files/tests/Unit/Repro/Issue12Test.php"
  claimed | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: a changed test's SHA-256" 1 || fail=1
  { claimed; issue 3 "$repo" OPEN accepted LabeledEvent:accepted:User Bug; } | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: a changed test, even beside another accepted issue" 1 || fail=1
  rm -f "$files/tests/Unit/Repro/Issue12Test.php"
  claimed | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: the test left out" 1 || fail=1
  claimed mallory | by | ISSUE_GATE_FILES=$files T="fix(x): a thing" case_ "C8 fails: a marker in a person's comment is not the bot's (no acceptance either)" 1 || fail=1
  rm -rf "$files"
  echo '{}' | WHO=Bot case_ "passes: a bot's pull request" 0 || fail=1
  echo '{}' | REQ=false case_ "passes: the gate is off" 0 || fail=1
  [ "$fail" -eq 0 ] && echo "all tests passed"
  exit "$fail"
fi

check
