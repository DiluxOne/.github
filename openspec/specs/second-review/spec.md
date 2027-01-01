# second-review

## Purpose

How a second review is run and when its answer is recorded, in the three places it runs: of a pull request (the `second-review` job of `.github/workflows/claude-review.yml`), of a change to the engine, from `main` (the `verdict` job of `.github/workflows/merge-verdict.yml`), and of a workflow patch before it is pushed (the `workflows-review` job of `.github/workflows/autopilot.yml`). Its answer is the evidence the merge decision, or the push of the patch, reads. The verification of the first review's findings (the `verify` step of `.github/workflows/claude-review.yml`) is run the same way, and is described here too.

## Requirements

### Requirement: A second review that finished is recorded whatever its turns
A second review SHALL run with no limit of turns, in each of the three places it runs and, where it is repeated with the next token, in its repeat, so that the answer of a run that finished is recorded however many turns it took. What bounds a run SHALL be its budget in money, the minutes of its step and its job, and tools that only read. A run that gives no answer SHALL leave no record and count as no review, never as a yes; of a pull request, its job SHALL fail.

#### Scenario: The review takes many turns
- **WHEN** a second review's model runs, of a pull request (with the first token or with the next one), of a change to the engine or of a workflow patch
- **THEN** no limit of turns is passed to it
- **TEST** tests/workflows/test_second_review_no_answer.py::test_no_limit_of_turns_can_lose_its_answer

#### Scenario: What bounds the review
- **WHEN** a second review's model runs, in any of those places
- **THEN** its budget in money, the minutes of its step and its read-only tools are set
- **TEST** tests/workflows/test_second_review_no_answer.py::test_c2_money_minutes_and_read_only_tools_still_bound_it

#### Scenario: The review gives no answer
- **WHEN** the model of a pull request's second review ends without an answer
- **THEN** nothing is recorded on the pull request and the step fails with the run's link
- **TEST** tests/workflows/test_second_review_no_answer.py::test_c1_the_workflow_fails_the_record_step_on_no_answer

### Requirement: A verification that finished is read whatever its turns
The verification of the first review's blockers and majors SHALL run with no limit of turns, in its first attempt and in its repeat with the next token, so that no finding it rejected goes out as a blocker or a major because its answer was dropped. What bounds a run SHALL be its budget in money, the minutes of its step and its job, and tools that only read. A run that gives no answer SHALL reject nothing.

#### Scenario: The verification takes many turns
- **WHEN** the verifier's model runs, with the first token or with the next one
- **THEN** no limit of turns is passed to it
- **TEST** tests/workflows/test_second_review_no_answer.py::test_no_limit_of_turns_can_lose_its_answer

#### Scenario: What bounds the verification
- **WHEN** the verifier's model runs, with the first token or with the next one
- **THEN** its budget in money, the minutes of its step and its read-only tools are set
- **TEST** tests/workflows/test_second_review_no_answer.py::test_c2_money_minutes_and_read_only_tools_still_bound_it
