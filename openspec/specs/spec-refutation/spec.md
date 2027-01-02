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

### Requirement: The check never passes its cap
What the check spends on one issue, its starts together, SHALL stay within `budgets-usd.spec-refutation`: each agent is given what is left, one whose cost cannot be read counts as all of it, and with nothing left no other agent SHALL start. The board SHALL name each item left unchecked, with why.

#### Scenario: The cap is reached with items left
- **WHEN** an agent spends what was left and items have no answer yet
- **THEN** no other agent starts, and the board names each of those items as not checked for the cap
- **TEST** tests/workflows/test_spec_refute_flow.py::test_c6_at_the_cap_no_other_agent_starts_and_the_board_names_what_is_left

#### Scenario: The issue starts again
- **WHEN** an earlier start of the issue spent part of the cap
- **THEN** the next one has only the rest
- **TEST** tests/workflows/test_spec_refute_flow.py::test_c6_what_a_start_spent_is_taken_off_the_next_ones_cap

### Requirement: The check reports and the Spec goes on as written
Whatever the check finds, and when it fails, the Spec SHALL reach the issue as its author wrote it, and the board SHALL say what was confirmed, false, imprecise, not verifiable or not checked. When the job that checks it is lost, nothing SHALL be applied until it runs again.

#### Scenario: A fact is false, or the check fails
- **WHEN** an agent answers that a fact is false, or the check's script ends with an error
- **THEN** the draft applies the author's Spec, and the board names the fact with why
- **TEST** tests/workflows/test_spec_refute_flow.py::test_the_spec_goes_on_as_written_whatever_the_check_finds_or_fails

#### Scenario: The Spec's author stopped
- **WHEN** the author left a stop, or no Spec
- **THEN** nothing is checked and what it left is applied as it is
- **TEST** tests/workflows/test_spec_refute_flow.py::test_an_outbox_with_a_stop_or_no_spec_is_left_as_it_is

#### Scenario: The job that checks it is lost
- **WHEN** the job that checks the Spec ends before it hands the Spec on
- **THEN** no Spec is applied, no draft opens, and the run says why
- **TEST** tests/workflows/test_spec_refute_flow.py::test_the_draft_applies_one_outbox_and_none_of_a_lost_job

### Requirement: A job that starts the CLI itself holds one kind of key
A job that keeps the CLI the token's chooser fetched SHALL hold no secret but the model's, mint no App token and write nothing with its own token, and SHALL give the chosen token to one step alone, the one that runs the check.

#### Scenario: A job asks for the CLI
- **WHEN** a job asks the chooser to keep the CLI
- **THEN** it is given its path, and every other job's CLI goes with the chooser as before
- **TEST** tests/workflows/test_claude_token_wiring.py::test_2062_the_cli_stays_only_for_the_job_that_asks_for_it

### Requirement: With the switch off a start is as it was without the check
With `spec-refutation.enabled` false in the organisation's policy, no agent of the check SHALL start, the draft SHALL apply the author's outbox itself, and the board SHALL get no key of the check. A repository's own file SHALL neither turn it on nor off.

#### Scenario: The switch is off
- **WHEN** a Spec ends and the policy has the check off
- **THEN** no agent of the check starts and the draft goes on from the author's outbox
- **TEST** tests/workflows/test_spec_refute_flow.py::test_c8_with_the_switch_off_no_agent_starts_and_the_start_is_todays

#### Scenario: The switch is on
- **WHEN** a start writes its Spec and the policy has the check on
- **THEN** the Spec is checked, whatever the repository's own file says of the switch
- **TEST** tests/workflows/test_spec_refute_flow.py::test_c8_with_the_switch_on_a_start_that_writes_a_spec_is_checked
