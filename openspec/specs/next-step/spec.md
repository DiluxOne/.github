# next-step

## Purpose

What is to be done next for an issue or a pull request is one answer, read from what it is now: `scripts/step_table.py` gives it from the item's facts (`scripts/facts.py`) with one table, so a new case is a row of that table, never one more pass that remembers what it tried. It says the step; nothing carries it out yet.

## Requirements

### Requirement: The step comes from the item's facts alone
`decide(facts, waits, steps, now)` SHALL give the one next step of an item: the step of the first row of its kind in `ROWS` whose facts all answer as the row asks, and, for a round, why. It SHALL read nothing but what it is given, and write nothing.

#### Scenario: The state of a known bug
- **GIVEN** the state of a bug recorded in `tests/table/bugs.yml`, with no fact missing to tell it from another
- **WHEN** the table is asked
- **THEN** it gives the step that bug's fix gives, or the one its report expected
- **TEST** `tests/workflows/test_table_bugs.py` `test_c1_the_table_gives_the_step_the_bugs_fix_gives`

#### Scenario: The facts cannot tell a known bug from another
- **GIVEN** a bug of `tests/table/bugs.yml` that names in `missing` the fact its state lacks
- **WHEN** the table is asked with what can be said of it
- **THEN** it gives the step the entry records in `gives`, and the bug does not count as covered
- **TEST** `tests/workflows/test_table_bugs.py` `test_c1_the_table_gives_the_step_the_bugs_fix_gives`

#### Scenario: A wait is read by a person
- **GIVEN** a required check with no run, or a read of GitHub that failed
- **WHEN** the step is a wait for it
- **THEN** its reason names that check, or says why the read failed, beside the fact
- **TEST** `tests/workflows/test_table_bugs.py` `test_c1_a_wait_names_the_check_or_the_read_it_waits_for`

#### Scenario: A red check only looks like one of the engine's own
- **GIVEN** a pull request of the autopilot whose only red check is a job of its own, named like the review, the merge decision or the merge verdict
- **WHEN** the table is asked
- **THEN** the step is a round for the checks, as for any other check of the change
- **TEST** `tests/workflows/test_table_bugs.py` `test_c1_a_check_that_only_looks_like_the_engines_starts_a_round`

#### Scenario: A developer asks for the step of a file of facts
- **WHEN** `step_table.py decide` is given what `facts.py read` printed
- **THEN** it prints the step, or the wait and why, and exits 2 on a file or a call it does not know
- **TEST** `tests/workflows/test_table_bugs.py` `test_c1_a_developer_passes_a_file_of_facts_and_sees_the_step`

#### Scenario: Asked twice of the same facts
- **WHEN** the same facts are given again, with no file, clock or GitHub to read
- **THEN** the answer is the same
- **TEST** `tests/workflows/test_table_waits.py` `test_c2_the_decision_reads_no_clock_no_file_and_no_github`

### Requirement: An answer that did not come is never taken for a no
When a fact the step depends on is `pending` or `unknown`, is not in the file, or says something the table does not know, the step SHALL be a wait that names that fact and since when, until that wait's longest time (`policy/waits.yml`).

#### Scenario: A fact of the row did not come
- **GIVEN** an item a row of the table answers for
- **WHEN** any of the facts that row declares is `pending` or `unknown`, alone or with others
- **THEN** the step is a wait that names it
- **TEST** `tests/workflows/test_table_waits.py` `test_c2_an_answer_that_did_not_come_is_a_wait_that_names_it`

#### Scenario: Any fact of the item did not come
- **WHEN** a fact is `pending` or `unknown`, whether the row declares it or not
- **THEN** the step is the one it was, or a wait for that fact, never a third
- **TEST** `tests/workflows/test_table_waits.py` `test_c2_no_answer_missing_anywhere_ever_gives_another_step`

#### Scenario: What it is given is no fact
- **WHEN** the file lacks a fact, or holds a state or a value the table does not know
- **THEN** the step is a wait for that fact
- **TEST** `tests/workflows/test_table_waits.py` `test_c2_what_the_table_cannot_read_is_no_answer`

#### Scenario: The facts do not say which kind of item it is
- **WHEN** only the facts an issue and a pull request share are given, and nothing holds the item
- **THEN** the step is a wait for `accepted`
- **TEST** `tests/workflows/test_table_waits.py` `test_c2_facts_that_do_not_say_which_kind_it_is_open_no_step`

### Requirement: A wait past its longest time ends in a step or in one question
Past the longest time of its fact, a wait SHALL give the engine's own steps for that fact, in order, each one once while the head and the facts say the same, each with the whole longest time to change something. With none left, a person SHALL be asked once, with the fact that is missing and since when. A fact whose longest time is `none` SHALL be waited for as long as it takes, and a limit SHALL count from its reset.

#### Scenario: Nothing changes
- **WHEN** time goes by, each step is taken and the facts say the same
- **THEN** the table gives each of the engine's own steps once, then a question to a person, then a wait
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_each_step_of_the_engines_own_is_tried_once_then_a_person_is_asked_once`

#### Scenario: It has no longest time
- **WHEN** the item waits for another issue, or for a person who has it already
- **THEN** it waits, and nobody is asked
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_what_has_no_longest_time_is_waited_for_and_asked_of_nobody`

#### Scenario: A limit stopped a job
- **WHEN** the model's or GitHub's limit has reset for the longest time of that fact
- **THEN** the step is the one of the job it stopped
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_a_limit_counts_from_its_reset_and_runs_the_job_it_stopped`

#### Scenario: Something changed
- **WHEN** the head moved, or a fact says something else, after a step was tried or a person was asked
- **THEN** the table starts again from the row's own step
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_what_changed_since_starts_again`

#### Scenario: An answer is missing only now
- **GIVEN** a step tried at this head long ago, and facts that say something else since
- **WHEN** a fact that does not say since when is `pending` or `unknown`
- **THEN** its longest time counts whole from now, never from that step
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_an_answer_missing_only_now_does_not_count_from_a_step_tried_before`

#### Scenario: The pull request is not the autopilot's
- **WHEN** the step for its fact would change its branch
- **THEN** the table does not give it
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_nothing_is_pushed_to_a_branch_that_is_not_the_autopilots`

#### Scenario: A round works on its branch
- **GIVEN** a pull request of the autopilot, a draft or ready, behind its base or in conflict
- **WHEN** a round works on it, or whether one does could not be read
- **THEN** the step is a wait for that round, and a draft only behind its base is updated once none does
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_nothing_is_pushed_to_a_branch_a_round_works_on`

#### Scenario: A pull request that is not the autopilot's asks for one thing alone
- **WHEN** GitHub did not start a workflow its base requires, or that could not be read
- **THEN** the workflow runs again once, and then a person is asked once; its merge state, checks, review or decision, unread alone, are neither a wait nor a question
- **TEST** `tests/workflows/test_table_past_longest.py` `test_c9_a_pull_request_of_somebody_else_asks_only_for_a_workflow_that_did_not_start`

### Requirement: The table is one of the engine's controls
A change to the table, to the facts, to their boundary or to the longest times SHALL be judged at its merge as a change to the engine's controls: the second review is asked for it by name.

#### Scenario: One of them changes alone
- **WHEN** a pull request changes one of those files and widens nothing
- **THEN** the merge decision asks the second review for that file as a control
- **TEST** `tests/workflows/test_controls_own_owners.py` `test_c14_a_change_to_one_of_them_is_judged_as_a_change_to_a_control`
