# spec-refutation

## Purpose

What a Spec says of today's code is checked, between the Spec and the draft pull request, by agents that did not write it and only read (`scripts/spec-refute.py`): each fact, each assumption, what it says of a revert, and each sentence elsewhere that says something of the code. The check reports; the Spec goes on as its author wrote it.

## Requirements

### Requirement: Every item ends with an answer or with why it has none
No agent SHALL be given more than 3 items, whatever the policy says, and an item an agent leaves unanswered SHALL be asked once more. Each item SHALL end `confirmed`, `imprecise`, `false` or `not verifiable`, or with no answer and the reason: the cap, the most the policy checks, no answer, or the time. An answer SHALL quote a line of the file it names as the commit has it; without one it is `not verifiable`.

#### Scenario: Eight facts
- **WHEN** a Spec with 8 facts is checked
- **THEN** no agent gets more than 3 of them, and each ends with an answer
- **TEST** tests/workflows/test_spec_refute.py::test_c2_eight_facts_no_agent_gets_more_than_three_and_each_ends_with_an_answer

#### Scenario: No agent answers for one
- **WHEN** an item is left unanswered twice
- **THEN** it is said to have no answer, and is not asked a third time
- **TEST** tests/workflows/test_spec_refute.py::test_c2_one_that_never_answers_is_said_to_have_no_answer

#### Scenario: The quote is not in the commit
- **WHEN** an agent answers with a quote that the file does not hold at the commit
- **THEN** the item is `not verifiable`
- **TEST** tests/workflows/test_spec_refute.py::test_a_quote_that_is_not_in_the_commit_proves_nothing

#### Scenario: More items than the policy checks
- **WHEN** a Spec has more items than the policy checks for its size
- **THEN** those a threat rests on are checked first, and the ones left out are said to be
- **TEST** tests/workflows/test_spec_refute.py::test_at_most_cuts_the_list_after_it_is_ordered_and_says_so

### Requirement: An agent of the check only reads
An agent of the check SHALL have no tool but Read, Glob and Grep, and its environment SHALL hold one token of the model's and no other secret.

#### Scenario: One agent starts
- **WHEN** an agent of the check starts
- **THEN** its tools are those three, its environment holds a PATH, an empty HOME and that token, and what is kept of its words has no token in it
- **TEST** tests/workflows/test_spec_refute.py::test_an_agent_only_reads_and_holds_one_token
