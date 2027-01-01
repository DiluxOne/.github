# spec-step-time-limit

## Purpose

What the end of an autopilot's run (`scripts/autopilot.py end`) does when the step that writes the Spec reached its own time limit before it finished: the run has no draft yet, and nothing a person could decide.

## Requirements

### Requirement: A Spec step cut by its time limit runs again before a person is asked
When the Spec's step failed, with no stop and no question in the run, and its job's log has the runner's own line that the action has timed out, the end SHALL treat it as a job the infrastructure failed: run again by the hourly sweep on the run's first and second attempt, then kept as an infrastructure retry while the issue has one left, and given to a person, with `needs-human`, only once those are spent. What it writes SHALL say that the Spec's step ran out of its time.

#### Scenario: The first or the second attempt is cut
- **WHEN** the run ends on its first or second attempt with the runner's line in the Spec job's log
- **THEN** the issue's board gets `infra_rerun` with the run, and nobody is asked
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c1_a_spec_step_cut_by_its_limit_is_run_again_twice

#### Scenario: The run stopped or asked
- **WHEN** the run left a stop or a question before its Spec step was cut
- **THEN** that is how it ends, and nothing is run again
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c1_a_stop_or_a_question_of_the_run_comes_first

#### Scenario: The re-runs are spent and a retry is left
- **WHEN** the third attempt is cut too and the issue has an infrastructure retry left
- **THEN** the board keeps the retry with the class `step timeout`, the issue says why, and nobody is asked
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c2_past_its_re_runs_it_waits_for_a_retry_with_nobody_asked
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c5_the_retry_keeps_the_class_on_the_board

#### Scenario: The retries are spent
- **WHEN** the third attempt is cut and no infrastructure retry is left
- **THEN** the issue gets `needs-human`, and the comment quotes the runner's line and says that the Spec's step ran out of its time
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c2_once_its_retries_are_spent_a_person_has_it_and_reads_why

### Requirement: Only the runner's own line says the Spec's step was cut
The end SHALL take the Spec's step as cut by its limit only from a whole line of the job's log that is the runner's: its timestamp, if any, the `##[error]` mark and the sentence, with the step's name and minutes or without them. A Spec step that failed with no such line, or whose log cannot be read, SHALL end as any other failure of the Spec.

#### Scenario: The agent or a command printed the words
- **WHEN** the log has the same words only inside another line, such as a JSON text, a quote or a command's error
- **THEN** no re-run is asked
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c4_the_words_printed_by_the_agent_ask_no_re_run
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c4_only_the_runners_whole_line_counts

#### Scenario: The Spec failed for another reason
- **WHEN** the log has no such line, is empty or cannot be read, or the Spec's step itself did not fail
- **THEN** the issue gets `needs-human` with the failed job named, and nothing is run again
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c3_with_no_line_of_the_runner_it_ends_as_before
- **TEST** tests/workflows/test_autopilot_spec_timeout.py::test_c3_a_spec_step_that_did_not_fail_is_not_read
