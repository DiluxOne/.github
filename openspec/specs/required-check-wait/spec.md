# required-check-wait

## Purpose

What the merge decision of a product's autopilot pull request (gate G7, `scripts/autopilot.py decide`) says while a required check of its head is still to come, and what the board keeps of it (`scripts/merge-method.py`), so that the pull request is always taken up again: by a fix round, or by the hourly sweep once the check is green.

## Requirements

### Requirement: A second review that blocks is answered without waiting for a check
When every criterion not met only waits for a required check of the head, and the second review blocks at that head, the decision SHALL refuse with the evidence that is missing, the second review's block in it and those criteria left out, which a fix round takes. A required check that did not run SHALL count as one to come only while another run of the head is going. With a second review that does not block, or that has not judged the head, the reason SHALL be the one it was.

#### Scenario: The check is pending and the second review blocks
- **GIVEN** a product's pull request whose criterion's required check is queued or in progress at the head
- **WHEN** its second review blocks at that head
- **THEN** the refusal starts with `evidence missing: `, names the block and not the pending criterion, and a fix round takes it
- **TEST** tests/workflows/test_check_wait_refusal.py::test_a_block_is_refused_as_missing_evidence_while_the_check_is_to_come

#### Scenario: The check failed
- **WHEN** the criterion's required check failed, or did not run with no other run of the head going, and the second review blocks
- **THEN** the refusal is the criterion's, with its check
- **TEST** tests/workflows/test_check_wait_refusal.py::test_a_check_that_is_not_to_come_is_refused_for_the_criterion

#### Scenario: The second review does not block
- **WHEN** the check is pending, and the second review does not block or has not judged the head
- **THEN** the decision waits for the check, or refuses for the criterion, as it does with no block
- **TEST** tests/workflows/test_check_wait_refusal.py::test_with_no_block_at_the_head_the_reason_is_the_one_it_was

### Requirement: A reason made only of check waits is kept whole on the board
When the decision leaves the merge to a person for a reason made only of required checks that are pending or did not run, the board SHALL keep that reason whole, on one line, whatever its length, so that the sweep reads it as a wait and decides the pull request again once at that head when its checks are green. Any other reason SHALL be cut at 300 characters.

#### Scenario: Many criteria wait for the same check
- **WHEN** the reason names a pending check, or one that did not run, for so many criteria that it is over 300 characters
- **THEN** the board has all of it, and the sweep decides the pull request again once every check of the head is green, once at that head
- **TEST** tests/workflows/test_check_wait_refusal.py::test_a_long_reason_of_check_waits_is_kept_whole_and_decided_again_once

#### Scenario: One part is no wait
- **WHEN** a part of a long reason says anything else, such as a check that failed
- **THEN** the board has its first 300 characters, and the sweep does not take it for a wait
- **TEST** tests/workflows/test_check_wait_refusal.py::test_a_long_reason_with_another_part_is_cut_and_is_no_wait
