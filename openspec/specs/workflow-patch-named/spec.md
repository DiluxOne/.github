# workflow-patch-named

## Purpose

Which secrets an autopilot's workflow patch may read or pass in a product because the accepted issue asks for them by name (`workflows_named` in `scripts/autopilot.py`), read from the lines `scripts/no-widening.py workflow-patch` gives.

## Requirements

### Requirement: A secret a patch reads or passes is asked for by its name
A line that says a job reads or passes secrets SHALL count as asked for only when each of its names is a whole token, `X` or `secrets.X`, of the PRD's Scope or Acceptance criteria. `(passes X)`, the key a secret is passed under to a called workflow, SHALL be read as the name `X`. A line with a part that has no name, as `(inherit)` or `(every secret)`, SHALL never count as asked for.

#### Scenario: A named secret is passed to a called workflow
- **WHEN** the PRD names a secret and the patch passes it, under its own name, to a called workflow
- **THEN** the line counts as asked for
- **TEST** `tests/workflows/test_product_workflow_patch_named.py` `test_2050_a_secret_passed_to_a_called_workflow_is_named_by_its_key`
- **TEST** `tests/repro/test_issue_2049.py` `test_a_secret_the_prd_names_is_named_when_passed_to_a_called_workflow`

#### Scenario: The job also changes what it runs
- **WHEN** that line stands beside the one that says the job changes what it runs, and the PRD names the workflow's file
- **THEN** the second review is asked about that file
- **TEST** `tests/repro/test_issue_2049.py` `test_the_second_review_is_asked_when_a_named_secret_is_passed_and_the_job_changes_what_it_runs`

#### Scenario: One secret is passed under the name of another
- **WHEN** the PRD names only one of the key and the secret read
- **THEN** the line does not count as asked for
- **TEST** `tests/workflows/test_product_workflow_patch_named.py` `test_2050_a_secret_passed_to_a_called_workflow_is_named_by_its_key`
- **TEST** `tests/repro/test_issue_2049.py` `test_a_secret_the_prd_does_not_name_is_still_refused_when_passed_to_a_called_workflow`

#### Scenario: A part has no name
- **WHEN** the line carries `(inherit)`, `(every secret)` or a malformed `(passes ...)`, also beside a named secret
- **THEN** the line does not count as asked for
- **TEST** `tests/workflows/test_product_workflow_patch_named.py` `test_2050_what_is_not_wholly_a_passed_key_has_no_name`
