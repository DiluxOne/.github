# second-review

## Purpose

How the second review of a pull request (the `second-review` job of `.github/workflows/claude-review.yml`) is run and when its answer is recorded. The record on the pull request is the evidence the merge decision reads.

## Requirements

### Requirement: A second review that finished is recorded whatever its turns
The second review SHALL run with no limit of turns, in its first attempt and in its repeat with the next token, so that the answer of a run that finished is recorded however many turns it took. What bounds a run SHALL be its budget in money, the minutes of its step and its job, and tools that only read. A run that gives no answer SHALL leave no record and fail the job.

#### Scenario: The review takes many turns
- **WHEN** the second review's model runs, with the first token or with the next one
- **THEN** no limit of turns is passed to it, and its budget, its minutes and its read-only tools are
- **TEST** tests/workflows/test_second_review_no_answer.py::test_no_limit_of_turns_can_lose_its_answer

#### Scenario: The review gives no answer
- **WHEN** the second review's model ends without an answer
- **THEN** nothing is recorded on the pull request and the step fails with the run's link
- **TEST** tests/workflows/test_second_review_no_answer.py::test_c1_the_workflow_fails_the_record_step_on_no_answer
