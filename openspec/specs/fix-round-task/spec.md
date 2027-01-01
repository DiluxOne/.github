# fix-round-task

## Purpose

What a fix round of an autopilot's ready pull request is given as its task: the prompt `scripts/autopilot.py prompt fix` writes from the maintainers' answers and from what the merge decision (gate G7) refused at the head.

## Requirements

### Requirement: A round with an answer and a refusal carries both
When the merge decision refused the pull request at its head for what a round can fix, and the round also carries the answer of a maintainer who decides, the round's task SHALL name the refusal's reason beside the answer, and SHALL ask for both: the refusal is fixed also when the answer was already carried out or does not say enough to act on.

#### Scenario: The description was refused and an answer is pending
- **GIVEN** a pull request refused at its head because its description does not match the code
- **WHEN** its fix round also carries a maintainer's answer
- **THEN** the round's task has the answer and the refusal's reason
- **TEST** tests/repro/test_issue_1907.py::test_a_round_with_a_pending_answer_and_a_refusal_at_the_head_carries_both_the_answer_and_the_refusals_reason
