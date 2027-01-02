# runner-shutdown

## Purpose

What the end of an autopilot's round (`scripts/autopilot.py end`) does when GitHub shut down or lost the runner the round worked on: the work job and its agent's step end `cancelled`, as they do when a person cancels the run, and only the job's log tells the two apart.

## Requirements

### Requirement: A round whose runner was shut down is run again even after a stop
When the work job and its agent's step ended `cancelled` and the job's log has the runner's own line that it was shut down or lost, the end SHALL take the round as one the infrastructure failed, whether or not a stop was written in it: on the run's first and second attempt the issue's board is marked for the hourly sweep to run it again, and the end writes no stop and adds no `needs-human`.

#### Scenario: A stop was written before the end read the log
- **GIVEN** a fix round in conflict with `main` that already has a stop comment
- **WHEN** it ends with the runner's shutdown line in the work job's log
- **THEN** its verdict is `rerun`, and the end adds no stop and no `needs-human`
- **TEST** tests/repro/test_issue_2022.py::test_a_fix_round_in_conflict_whose_runner_was_shut_down_is_run_again_even_after_a_stop

### Requirement: A person's cancel and an open question are not run again
A cancelled round whose log has no such line of the runner SHALL end on the stop it wrote, and a round that asked a question SHALL wait for its answer whatever the log shows.

#### Scenario: A person cancelled a round that had stopped
- **WHEN** the work job's log says only that the operation was canceled, and the round wrote a stop
- **THEN** the round ends stopped, and nothing is marked to run again
- **TEST** tests/workflows/test_autopilot_infra_rerun.py::test_a_persons_cancel_after_a_stop_stays_stopped

#### Scenario: The round asked a question before the shutdown
- **WHEN** the log has the runner's shutdown line, and the round wrote a question
- **THEN** the round waits for the answer, and nothing is marked to run again
- **TEST** tests/workflows/test_autopilot_infra_rerun.py::test_a_question_asked_before_the_shutdown_still_waits
