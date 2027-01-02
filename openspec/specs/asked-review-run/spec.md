# asked-review-run

## Purpose

When the hourly sweep (`scripts/autopilot.py sweep decision-rerun`) runs a review that was asked for at the head of a product's pull request, where no run of the pipeline follows the ask by itself.

## Requirements

### Requirement: A review asked for runs while only checks that do not hold it are red
The sweep SHALL run the head's last pipeline run again, once per ask, for a review asked for at that head when every check is green, or every red one is code scanning's or the review's own: exactly `review / Claude review`, published by the App `github-actions`, which stays red until that review runs. Any other check that is red or has not ended, and a commit status that is not green, SHALL hold it. No merge decision SHALL run again while the review's own check is red.

#### Scenario: Only the review's own check is red
- **GIVEN** a product's pull request with a review asked for at its head
- **WHEN** the sweep runs and the only red check is the review's own
- **THEN** the head's last pipeline run runs again, and the next sweep runs nothing for the same ask
- **TEST** tests/repro/test_issue_1920.py::test_a_review_asked_for_at_the_head_runs_once_while_only_its_own_check_is_red

#### Scenario: Another check holds it, or there is nothing to run
- **WHEN** the review's own check is red and another check is red or has not ended, or the review asked for already ran, or none was asked for
- **THEN** nothing runs again
- **TEST** tests/repro/test_issue_1920.py::test_no_review_runs_when_it_was_run_or_another_check_is_red_or_none_was_asked
