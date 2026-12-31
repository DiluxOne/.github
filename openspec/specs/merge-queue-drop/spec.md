# merge-queue-drop

## Purpose

What the hourly sweep (`.github/workflows/autopilot-sweep.yml`) does with a ready autopilot pull request the merge queue dropped at its head while a check is red there.

## Requirements

### Requirement: A drop does not wait for a red check's run to end
The sweep SHALL ask to run a red check again before it answers the merge queue's drop, and SHALL answer the drop in the same pass when GitHub refuses every re-run it asked for because the runs are still going, also when the red check is the repository's own and passes on the default branch. It answers a drop only for a pull request whose issue is accepted, with no failed gate, no `needs-human` and no `autopilot:continue` already asked for.

#### Scenario: The run of the red check still goes
- **WHEN** the queue dropped the pull request at its head on failed checks, nothing answered the drop, and the run of its red check is in progress
- **THEN** the sweep asks for the drop's fix round, once
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1934_c1_a_drop_is_answered_while_the_run_of_its_own_red_check_still_goes`
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1935_a_drop_is_answered_while_the_red_jobs_run_still_goes`

#### Scenario: The drop was already answered
- **WHEN** the next pass reads the same drop, answered at that head, with the run still in progress
- **THEN** the sweep asks for no second round
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1934_c2_that_drop_already_answered_gets_no_second_round`

#### Scenario: The queue never dropped it
- **WHEN** the run of a red check is in progress and the queue never dropped the pull request
- **THEN** the sweep starts nothing
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1934_c3_one_never_dropped_starts_nothing_while_that_run_goes`

#### Scenario: The run ended and has a re-run left
- **WHEN** the run of the red check has ended and can run again
- **THEN** the sweep runs the check again and leaves the drop for a later pass
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1934_c4_an_ended_run_with_a_re_run_left_runs_again_first`

#### Scenario: The red check has no step
- **WHEN** a check of the repository's own is red at the head and the sweep finds no step for the head's checks
- **THEN** the sweep leaves the drop as it is
- **TEST** `tests/workflows/test_sweep_answers_queue_drop.py` `test_1934_an_own_red_check_with_no_step_leaves_the_drop_as_before`
