# refusal-fix-round

## Purpose

When the fix round that a refusal of the merge decision (gate G7) asks for, at the head of an autopilot's ready pull request, is still to come and when it is over: what `scripts/autopilot.py refusal-fix` answers the decision, and what the pull request's board says it waits on (`scripts/waiting.py`).

## Requirements

### Requirement: A fix round that ran with nothing pushed is over
When the merge decision refuses a pull request again at the same head for the same kind of reason, the fix round it asked for SHALL be taken as over once a round started since the ask and ended, also when it pushed nothing and so spent none of the fix rounds. No other round SHALL then be asked at that head for that kind of reason, and the board SHALL not say that it waits on one. Until then the round SHALL be answered as asked, and asked only once.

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

#### Scenario: The round was asked before the board kept when the last one had started
- **WHEN** the board does not say when the last round had started at the ask
- **THEN** the round is taken as over only once the fix rounds spent grow
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_a_round_that_did_not_end_is_still_to_come
- **TEST** tests/workflows/test_autopilot_finding_rounds.py::test_refusal_fix_asks_for_one_round_per_head

### Requirement: The board names the refusal whose round is over and whom it waits on
When the merge decision refuses an autopilot's ready pull request again at the same head, for a kind of reason whose fix round there is over, the pull request's board SHALL name that refusal and SHALL wait on the maintainer. It SHALL NOT promise a round or a check of the next sweep, and SHALL NOT ask for a merge. While a fix round is left it SHALL ask for an answer in words, which starts the next round; with the rounds spent it SHALL say how to give one more. This SHALL hold too when the head's only failed checks are the engine's own verdict or ones the refusal names; any other failed check, and a round still to come, under way, lost or sent back, SHALL keep what the board says of them.

#### Scenario: The refusal stands after its round
- **GIVEN** a round asked for a refusal that ran at the head and pushed nothing
- **WHEN** the decision refuses that head again for the same kind of reason, on a green head or with only the verdict or the checks it names failed
- **THEN** the board names the refusal, waits on the maintainer and asks for an answer in words
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_refusal_still_standing_is_named_on_the_maintainer
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_reason_the_board_cut_is_still_the_refusal_asked_for

#### Scenario: The description still does not match
- **WHEN** what it refuses again is a description that does not match the code
- **THEN** the board says so and asks the maintainer to correct it or take it over, and no other round is asked for
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_description_still_refused_asks_the_maintainer_and_no_other_round

#### Scenario: The rounds are spent
- **WHEN** the refusal stands and no fix round is left
- **THEN** the board names the refusal and says how the maintainer gives one more round
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_with_the_rounds_spent_it_names_the_refusal_and_how_to_give_one_more

#### Scenario: An answer's round pushes nothing either
- **WHEN** another round runs at that head and the refusal still stands
- **THEN** it is a new step, so the maintainer is mentioned again
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_second_round_in_vain_is_a_new_step_to_mention

#### Scenario: The engine's verdict refuses it again
- **WHEN** the verdict refuses the head again for what its round was for, with rounds left
- **THEN** the verdict's own job writes that wait on the board, unless the board says it already, waits on a stop, or a round is asked for again
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_the_verdicts_job_writes_whom_the_refusal_waits_on
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_the_verdicts_job_leaves_a_stop_and_a_round_to_come_as_they_are

#### Scenario: The merge decision stopped it
- **WHEN** the decision handed the pull request to a person for that refusal at that head
- **THEN** the board names the refusal beside what the person does
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_the_stop_of_the_merge_decision_names_its_refusal

#### Scenario: Something else holds it
- **WHEN** a check the refusal does not name failed, a round is still to come, or the pull request is not the autopilot's own, ready for review
- **THEN** the board says of it what it says without the refusal
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_red_check_the_refusal_does_not_name_keeps_its_own_answer
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_a_round_still_to_come_or_under_way_is_still_announced
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_only_the_autopilots_own_ready_pull_request_reads_it

#### Scenario: The repository is private
- **WHEN** the public view of what waits counts such a pull request of a private repository
- **THEN** it says that a refusal stands, and never which
- **TEST** tests/workflows/test_refusal_round_over_board.py::test_the_public_view_never_says_a_private_repositorys_refusal
