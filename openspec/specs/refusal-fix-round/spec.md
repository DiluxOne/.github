# refusal-fix-round

## Purpose

When the fix round that a refusal of the merge decision (gate G7) asks for, at the head of an autopilot's ready pull request, is still to come and when it is over: what `scripts/autopilot.py refusal-fix` answers the decision, and what the pull request's board says it waits on (`scripts/waiting.py`).

## Requirements

### Requirement: A fix round that ran with nothing pushed is over
When the merge decision refuses a pull request again at the same head and for the same kind of reason, the round asked for SHALL be taken as over once another round started since the ask, none is under way, no lost round waits to be made up for, and its end did not send it back for another round after a silent end at that head; this holds also when the round pushed nothing and so spent none of the pull request's fix rounds. No other round SHALL then be asked at that head for that kind of reason, and the board SHALL not say that the pull request waits on the autopilot's fix round for it. Until then the round SHALL be answered as asked, with nothing asked twice. A board whose round was asked before it kept when the last round had started SHALL be read by the fix rounds spent alone.

#### Scenario: The round ran and pushed nothing
- **GIVEN** a pull request whose refusal at its head asked for a fix round
- **WHEN** that round starts and ends with no commit, and the decision refuses it again at that head for the same kind of reason
- **THEN** the round is not answered as still asked, and no other is asked at that head
- **TEST** tests/repro/test_issue_2080.py::test_a_round_that_ran_and_pushed_nothing_is_not_answered_as_still_asked
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_a_round_that_ran_and_pushed_nothing_is_over

#### Scenario: The round did not start yet
- **WHEN** the decision refuses it again at that head before a round started since the ask
- **THEN** the round is answered as asked, and its continue is asked for once
- **TEST** tests/repro/test_issue_2080.py::test_a_round_asked_and_not_started_yet_is_asked_once
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_the_ask_keeps_when_the_last_round_had_started

#### Scenario: The round started and is not over
- **WHEN** the round is under way, was lost and is not made up for, or was sent back after a silent end at that head
- **THEN** the round is answered as asked, and nothing more is asked
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_a_round_that_did_not_end_is_still_to_come

#### Scenario: The board says the same
- **WHEN** the board of a pull request refused at its head says whom it waits on
- **THEN** it names the autopilot's fix round while that round is still to come, and no longer once it is over
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_the_board_says_the_round_is_over_when_the_decision_does
