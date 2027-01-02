# merge-queue-drop

## Purpose

What the engine takes the merge queue's drop of an autopilot pull request for, and what the hourly sweep (`.github/workflows/autopilot-sweep.yml`) does with a ready one the queue dropped at its head while a check is red there.

## Requirements

### Requirement: A drop does not wait for a red check's run to end
The sweep SHALL ask to run a red check again before it answers the merge queue's drop, and SHALL answer the drop in the same pass when GitHub refuses every re-run it asked for because the runs are still going, also when the red check is the repository's own and passes on the default branch. It answers a drop only for a pull request whose issue is accepted, with no failed gate, no `needs-human` and no `autopilot:continue` already asked for.

#### Scenario: The run of the red check still goes
- **WHEN** the queue dropped the pull request at its head on failed checks, nothing answered the drop, and the run of its red check is in progress
- **THEN** the sweep asks for the drop's fix round, once
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1934_c1_a_drop_is_answered_while_the_run_of_its_own_red_check_still_goes
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1935_a_drop_is_answered_while_the_red_jobs_run_still_goes

#### Scenario: The drop was already answered
- **WHEN** the next pass reads the same drop, answered at that head, with the run still in progress
- **THEN** the sweep asks for no second round
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1934_c2_that_drop_already_answered_gets_no_second_round

#### Scenario: The queue never dropped it
- **WHEN** the run of a red check is in progress and the queue never dropped the pull request
- **THEN** the sweep starts nothing
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1934_c3_one_never_dropped_starts_nothing_while_that_run_goes

#### Scenario: The run ended and has a re-run left
- **WHEN** the run of the red check has ended and can run again
- **THEN** the sweep runs the check again and leaves the drop for a later pass
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1934_c4_an_ended_run_with_a_re_run_left_runs_again_first

#### Scenario: The red check has no step
- **WHEN** a check of the repository's own is red at the head and the sweep finds no step for the head's checks
- **THEN** the sweep leaves the drop as it is
- **TEST** tests/workflows/test_sweep_answers_queue_drop.py::test_1934_an_own_red_check_with_no_step_leaves_the_drop_as_before

### Requirement: A check its time limit cut is a failed check of the merge group
The engine SHALL take a run of the pull request's last merge group that GitHub ended `cancelled` as a failed run of that group when GitHub says, in the annotations or the log of one of its cancelled jobs, that the job's time limit cut it, whatever the job's name: the drop is one on a check of its own, kept on the board under the names of the run's failed jobs, the cut one among them. A run cancelled for anything else, or whose jobs' annotations and logs could not be read, SHALL NOT count as failed.

#### Scenario: A job's time limit cut the group's run
- **WHEN** the queue drops the pull request and its last group's run ended `cancelled` because a job hit its time limit, with or without other jobs red
- **THEN** the same head does not go back to the queue, and the drop is answered as one on a failed check
- **TEST** tests/repro/test_issue_2130.py::test_a_merge_group_cut_by_a_jobs_time_limit_is_not_put_back_as_having_no_failed_check
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_a_group_its_time_limit_cut_is_answered_as_a_failed_check
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_the_limit_is_read_from_the_log_when_the_annotations_cannot_be

#### Scenario: The drop is kept on the board
- **WHEN** the engine keeps the drop of a group a job's time limit cut
- **THEN** the board's entry names the job that was cut beside the group's failed jobs
- **TEST** tests/repro/test_issue_2130.py::test_the_drop_of_a_group_cut_by_a_time_limit_is_counted_under_the_job_that_was_cut
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_the_drop_names_the_cut_job_whatever_its_page
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_a_group_with_a_failed_run_and_a_cut_one_keeps_both

#### Scenario: The fix round reads the cut job's log
- **WHEN** the drop's fix round starts
- **THEN** the log its agent reads has the cut job's, after what GitHub said of its time limit
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_the_fix_round_reads_the_cut_jobs_log_with_what_github_said

#### Scenario: The group was cancelled for anything else
- **WHEN** the last group's run ended `cancelled` and GitHub names no time limit on its jobs, or that could not be read
- **THEN** the drop is one with no failed check of its own, and is not kept on the board
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_a_group_cancelled_otherwise_goes_back_to_the_queue

#### Scenario: The time limit cut an older group
- **WHEN** a job's time limit cut a group before the pull request's last one, and nothing failed in the last
- **THEN** the older group's run does not count
- **TEST** tests/workflows/test_queue_drop_time_limit.py::test_only_the_last_groups_cancelled_runs_are_read
