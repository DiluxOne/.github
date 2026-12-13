"""#1127: on an autopilot pull request ready for review, with no
`needs-human` and a board that waits on someone else, a comment of its own
from who decides ("change the title and the changelog") was dropped without
a word: review-reply.yml read it as a reply to the review, and the review
answers only an @mention (DiluxOne/diluxone-mail-wordpress#107). Such a
comment is now a hint, "ready": one fix round from it, as a stop's answer on
a ready pull request (#1009). A reply in a review thread stays a reply."""
import importlib.util
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts/autopilot.py")
autopilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(autopilot)
WORKFLOW = (ROOT / ".github/workflows/review-reply.yml").read_text(encoding="utf-8")


def hint(labels, waits, ready_top):
    assert "ready_top" in inspect.signature(autopilot.hint_of).parameters, "hint_of cannot tell a ready pull request's own comment"
    return autopilot.hint_of(labels, True, waits, "", ready_top)


def test_a_comment_on_a_ready_pull_request_is_a_fix_round():
    assert hint(["autopilot"], {"role": "the maintainer"}, True) == "ready"


def test_a_reply_in_a_thread_or_on_a_draft_stays_a_reply():
    assert hint(["autopilot"], {"role": "the maintainer"}, False) == ""


def test_a_stop_and_a_wait_on_the_autopilot_keep_their_meaning():
    assert autopilot.hint_of(["autopilot", "needs-human"], True, None, "stop") == "stop"
    assert hint(["autopilot"], {"role": autopilot.WAITS_ON_AUTOPILOT}, True) == "waits"
    assert hint(["type:fix"], {"role": "the maintainer"}, True) == ""


def test_the_workflow_takes_the_ready_hint_into_a_fix_round():
    assert 'READY_TOP="$ready_top"' in WORKFLOW, "review-reply.yml never says the pull request is ready"
    assert "case $hint in waits|ready) ;; *) nothing ;; esac" in WORKFLOW, "a ready hint is still dropped"
    assert 'if [ "$hint" = ready ]; then\n              draft=false' in WORKFLOW, "a ready hint does not reach the fix round's board"


def test_the_fix_round_reads_the_comment_that_started_it():
    """C1: with no stop and no `/autopilot more`, the round reads the
    decider's comments from its answered_stop on, and nothing before."""
    assert "since_at" in inspect.signature(autopilot.answer_comments).parameters, "the fix round cannot read from the comment's time"
    comments = [{"body": "old note", "createdAt": "2026-12-13T01:00:00Z", "author": {"login": "pablo"}},
                {"body": "Change the title and the changelog.", "createdAt": "2026-12-13T02:25:58Z", "author": {"login": "pablo"}}]
    got = autopilot.answer_comments(comments, {"pablo"}, ended_only=True, from_more=True, since_at="2026-12-13T02:25:58Z")
    assert [text for _, _, text in got] == ["Change the title and the changelog."], got
    assert 'SINCE="${ANSWERED_AT:-}"' in (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")


def test_only_an_open_pull_requests_own_comment_that_is_no_command():
    """The review's findings: an issue's comment, a closed pull request, a
    `/command` or an @dilux-bot question start no round; two comments keep
    the earliest unread time."""
    assert '[ "$IS_PR" = true ] && [ "$command" = false ]' in WORKFLOW, "an issue's comment or a command counts"
    assert '"OPEN false") ready_top=true' in WORKFLOW, "a closed pull request's comment counts"
    assert 'case $COMMENT_BODY in /*|*"@${DX_BOT_LOGIN%\\[bot\\]}"*) command=true' in WORKFLOW
    assert '[[ "$was" > "$at" ]] || at=$was' in WORKFLOW, "a second comment hides the first"
