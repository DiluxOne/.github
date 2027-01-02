# access-evidence

## Purpose

What the merge decision (gate G7, `evidence_missing` in `scripts/autopilot.py`) takes as evidence, in a product, when the first review answers `yes` for Access on a workflow file: the second review's answer for that file, or a test that an unauthorised user is refused.

## Requirements

### Requirement: A workflow's access is judged by the second review's answer for it
When the first review answers `yes` for Access on a workflow file of `.github/workflows/`, the merge decision SHALL take the second review's answer for that file in place of a test that an unauthorised user is refused, which a workflow's secret or permission cannot show. It SHALL do so only when the second review's record is of the head, does not block, answers `yes` (the accepted issue asks for it) to at least one widening of that file, and leaves none of that file's widenings that it answered or read itself without a `yes`. In every other case the test SHALL still be asked.

#### Scenario: The second review finds the issue asks for the workflow's widenings
- **WHEN** the second review at the head does not block and answers `yes` to each widening of that workflow
- **THEN** no evidence is missing for Access, as when the first review answers `unsure`
- **TEST** tests/repro/test_issue_2092.py::test_a_workflows_access_yes_with_a_second_review_that_asks_for_it_misses_nothing
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_the_second_reviews_yes_for_that_file_takes_the_tests_place

#### Scenario: The second review is missing or blocks
- **WHEN** there is no second review at the head, or it blocks or gives no verdict
- **THEN** the test is still asked, and the second review is named too
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_second_review_missing_or_blocking_still_lacks_the_test

#### Scenario: A widening of the workflow is not answered yes
- **WHEN** the second review answers `no` or `unsure` to a widening of that workflow, or reads one itself and does not answer it
- **THEN** the test is still asked
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_widening_not_answered_yes_still_lacks_the_test

#### Scenario: No widening of the workflow can be named
- **WHEN** the second review answers for no widening of that workflow by its name
- **THEN** the test is still asked
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_workflow_with_no_widening_named_still_lacks_the_test
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_another_files_answer_changes_nothing_for_this_one

#### Scenario: The record is malformed
- **WHEN** the second review's answers do not have the shape the record gives them
- **THEN** they count as not answered, and the decision goes on
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_malformed_record_is_no_answer_and_stops_nothing

#### Scenario: The access is in another file
- **WHEN** the `yes` is on a file that is not a workflow of `.github/workflows/`, or another file of the same pull request has an access of its own
- **THEN** the test is still asked for that file
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_file_that_is_no_workflow_still_lacks_the_test
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_the_products_own_file_beside_the_workflow_still_lacks_the_test

#### Scenario: The reason is another one
- **WHEN** the access is read from git, or the first review's `yes` is for Security
- **THEN** the test is still asked
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_an_access_git_reads_still_lacks_the_test
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_a_security_yes_on_the_workflow_still_lacks_the_test

#### Scenario: Git reads a widening the second review left out
- **WHEN** the second review answers for one widening of the workflow and not for another that git reads
- **THEN** the merge is refused, naming the one not answered
- **TEST** tests/workflows/test_workflow_access_evidence.py::test_the_merge_decision_takes_it_and_refuses_a_widening_left_out
