# next-step

## Purpose

What is to be done next for an issue or a pull request is one answer, read from what it is now: `scripts/step_table.py` gives it from the item's facts (`scripts/facts.py`) with one table, so a new case is a row of that table, never one more pass that remembers what it tried. The steps carried out are still today's: in a repository set to `decision-engine: compare`, `scripts/step_run.py` sets the table's beside them and writes down where they differ.

## Requirements

### Requirement: The step comes from the item's facts alone
`decide(facts, waits, steps, now)` SHALL give the one next step of an item: the step of the first row of its kind in `ROWS` whose facts all answer as the row asks, and, for a round, why. It SHALL read nothing but what it is given, and write nothing.

#### Scenario: The state of a known bug
- **GIVEN** the state of a bug recorded in `tests/table/bugs.yml`, with no fact missing to tell it from another
- **WHEN** the table is asked
- **THEN** it gives the step that bug's fix gives, or the one its report expected
- **TEST** tests/workflows/test_table_bugs.py::test_c1_the_table_gives_the_step_the_bugs_fix_gives

#### Scenario: The facts cannot tell a known bug from another
- **GIVEN** a bug of `tests/table/bugs.yml` that names in `missing` the fact its state lacks
- **WHEN** the table is asked with what can be said of it
- **THEN** it gives the step the entry records in `gives`, and the bug does not count as covered
- **TEST** tests/workflows/test_table_bugs.py::test_c1_the_table_gives_the_step_the_bugs_fix_gives

#### Scenario: A wait is read by a person
- **GIVEN** a required check with no run, or a read of GitHub that failed
- **WHEN** the step is a wait for it
- **THEN** its reason names that check, or says why the read failed, beside the fact
- **TEST** tests/workflows/test_table_bugs.py::test_c1_a_wait_names_the_check_or_the_read_it_waits_for

#### Scenario: A red check only looks like one of the engine's own
- **GIVEN** a pull request of the autopilot whose only red check is a job of its own, named like the review, the merge decision or the merge verdict
- **WHEN** the table is asked
- **THEN** the step is a round for the checks, as for any other check of the change
- **TEST** tests/workflows/test_table_bugs.py::test_c1_a_check_that_only_looks_like_the_engines_starts_a_round

#### Scenario: A developer asks for the step of a file of facts
- **WHEN** `step_table.py decide` is given what `facts.py read` printed
- **THEN** it prints the step, or the wait and why, and exits 2 on a file or a call it does not know
- **TEST** tests/workflows/test_table_bugs.py::test_c1_a_developer_passes_a_file_of_facts_and_sees_the_step

#### Scenario: Asked twice of the same facts
- **WHEN** the same facts are given again, with no file, clock or GitHub to read
- **THEN** the answer is the same
- **TEST** tests/workflows/test_table_waits.py::test_c2_the_decision_reads_no_clock_no_file_and_no_github

### Requirement: An answer that did not come is never taken for a no
When a fact the step depends on is `pending` or `unknown`, is not in the file, or says something the table does not know, the step SHALL be a wait that names that fact and since when, until that wait's longest time (`policy/waits.yml`).

#### Scenario: A fact of the row did not come
- **GIVEN** an item a row of the table answers for
- **WHEN** any of the facts that row declares is `pending` or `unknown`, alone or with others
- **THEN** the step is a wait that names it
- **TEST** tests/workflows/test_table_waits.py::test_c2_an_answer_that_did_not_come_is_a_wait_that_names_it

#### Scenario: Any fact of the item did not come
- **WHEN** a fact is `pending` or `unknown`, whether the row declares it or not
- **THEN** the step is the one it was, or a wait for that fact, never a third
- **TEST** tests/workflows/test_table_waits.py::test_c2_no_answer_missing_anywhere_ever_gives_another_step

#### Scenario: What it is given is no fact
- **WHEN** the file lacks a fact, or holds a state or a value the table does not know
- **THEN** the step is a wait for that fact
- **TEST** tests/workflows/test_table_waits.py::test_c2_what_the_table_cannot_read_is_no_answer

#### Scenario: The facts do not say which kind of item it is
- **WHEN** only the facts an issue and a pull request share are given, and nothing holds the item
- **THEN** the step is a wait for `accepted`
- **TEST** tests/workflows/test_table_waits.py::test_c2_facts_that_do_not_say_which_kind_it_is_open_no_step

### Requirement: A wait past its longest time ends in a step or in one question
Past the longest time of its fact, a wait SHALL give the engine's own steps for that fact, in order, each one once while the head and the facts say the same, each with the whole longest time to change something. With none left, a person SHALL be asked once, with the fact that is missing and since when. A fact whose longest time is `none` SHALL be waited for as long as it takes, and a limit SHALL count from its reset.

#### Scenario: Nothing changes
- **WHEN** time goes by, each step is taken and the facts say the same
- **THEN** the table gives each of the engine's own steps once, then a question to a person, then a wait
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_each_step_of_the_engines_own_is_tried_once_then_a_person_is_asked_once

#### Scenario: It has no longest time
- **WHEN** the item waits for another issue, or for a person who has it already
- **THEN** it waits, and nobody is asked
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_what_has_no_longest_time_is_waited_for_and_asked_of_nobody

#### Scenario: A limit stopped a job
- **WHEN** the model's or GitHub's limit has reset for the longest time of that fact
- **THEN** the step is the one of the job it stopped
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_a_limit_counts_from_its_reset_and_runs_the_job_it_stopped

#### Scenario: Something changed
- **WHEN** the head moved, or a fact says something else, after a step was tried or a person was asked
- **THEN** the table starts again from the row's own step
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_what_changed_since_starts_again

#### Scenario: An answer is missing only now
- **GIVEN** a step tried at this head long ago, and facts that say something else since
- **WHEN** a fact that does not say since when is `pending` or `unknown`
- **THEN** its longest time counts whole from now, never from that step
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_an_answer_missing_only_now_does_not_count_from_a_step_tried_before

#### Scenario: The pull request is not the autopilot's
- **WHEN** the step for its fact would change its branch
- **THEN** the table does not give it
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_nothing_is_pushed_to_a_branch_that_is_not_the_autopilots

#### Scenario: A round works on its branch
- **GIVEN** a pull request of the autopilot, a draft or ready, behind its base or in conflict
- **WHEN** a round works on it, or whether one does could not be read
- **THEN** the step is a wait for that round, and a draft only behind its base is updated once none does
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_nothing_is_pushed_to_a_branch_a_round_works_on

#### Scenario: A pull request that is not the autopilot's asks for one thing alone
- **WHEN** GitHub did not start a workflow its base requires, or that could not be read
- **THEN** the workflow runs again once, and then a person is asked once; its merge state, checks, review or decision, unread alone, are neither a wait nor a question
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_a_pull_request_of_somebody_else_asks_only_for_a_workflow_that_did_not_start

### Requirement: The table is compared with today's step and changes nothing
In a repository whose `decision-engine` is `compare`, the hourly sweep SHALL ask the table for the step of each item its passes decide on, right before they act or where they leave it, and SHALL add one line to `table-differences.jsonl` when the two differ: both answers with their reasons, and the state of each fact, never its value. Only today's step SHALL be carried out, whatever becomes of the comparison.

#### Scenario: The two differ
- **WHEN** today's code and the table give another step for the same item
- **THEN** one line says both, and nothing is written on GitHub for it
- **TEST** tests/workflows/test_table_compare.py::test_c4_two_that_differ_give_one_line_with_both_answers
- **TEST** tests/workflows/test_table_compare.py::test_c4_nothing_changes_on_github

#### Scenario: The two agree
- **WHEN** they give the same step, or neither does anything
- **THEN** nothing is written
- **TEST** tests/workflows/test_table_compare.py::test_c4_two_that_agree_give_none
- **TEST** tests/workflows/test_table_compare.py::test_c4_what_does_nothing_is_the_same_whatever_it_is_called

#### Scenario: Today's step goes on
- **GIVEN** a repository at `compare`, and a comparison that fails
- **WHEN** the sweep passes over an item
- **THEN** it is compared before the act, and the calls of GitHub are the ones it makes in a repository at `today`
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_sweep_compares_right_before_its_own_step_and_takes_that_one
- **TEST** tests/workflows/test_table_compare.py::test_c4_so_does_the_pass_that_starts_a_missed_one

#### Scenario: The facts could not be read
- **WHEN** GitHub refuses, fails or limits the read
- **THEN** the table's step is a wait, the line shows each fact as `unknown`, and the job does not fail
- **TEST** tests/workflows/test_table_compare.py::test_c4_facts_that_could_not_be_read_are_a_wait_and_exit_0

### Requirement: Each repository says what decides its next step
`decision-engine`, in a repository's entry of `repos.yml`, SHALL be `today` when absent. The configuration's check SHALL take `today` and `compare` and refuse any other value, `table` among them until the switch is there; a value it did not refuse and that is not known SHALL count as `today`, with a warning. Where it is not `table`, the script that carries out the table's step SHALL read and carry out nothing.

#### Scenario: The setting is read
- **WHEN** an entry has no value, one of the three, or another
- **THEN** it is `today`, that one, or `today` with a warning
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_setting_is_today_unless_the_entry_says

#### Scenario: The setting is checked
- **WHEN** a repository's entry says `table`, or a word that is none of them
- **THEN** the check fails and names the repository
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_check_takes_today_and_compare_and_refuses_table_until_the_switch

#### Scenario: The carrier is asked where the table does not decide
- **WHEN** `step_run.py run` is called for a repository at `today` or `compare`
- **THEN** it says so, and GitHub is not called
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_carrier_does_nothing_where_the_table_does_not_decide

### Requirement: A step taken three times with nothing changed is a person's
In a repository whose `decision-engine` is `table`, a step the table gives SHALL be written on the item's board before it is carried out. One that failed SHALL be taken again by the next call. At three times for the same head, the same facts and the same engine, whoever wrote them, or when the table has nothing left to try, a person SHALL be asked once: `needs-human`, and one comment that names what was tried, how many times and since when, and the fact that is missing. A question that could not be written SHALL count as not asked.

#### Scenario: The same step fails three times
- **WHEN** a step fails at each of three calls, and the facts say the same
- **THEN** the next call asks a person with what was tried, and the calls after it wait
- **TEST** tests/workflows/test_table_one_step.py::test_c7_a_step_that_fails_three_times_asks_a_person_once_with_what_was_tried

#### Scenario: Something changed in between
- **WHEN** the head, a fact or the engine is another one than those the three were for
- **THEN** the step is taken, and counts from one
- **TEST** tests/workflows/test_table_one_step.py::test_c7_what_changed_counts_from_one_again

#### Scenario: The question is not written
- **WHEN** GitHub refuses the comment
- **THEN** the board says what it said before, and the next call asks
- **TEST** tests/workflows/test_table_one_step.py::test_c7_a_question_that_could_not_be_written_was_not_asked

#### Scenario: The steps of the table end
- **WHEN** each of the table's steps for a fact was carried out and nothing changed
- **THEN** the question names each one, in order
- **TEST** tests/workflows/test_table_one_step.py::test_c7_the_question_names_every_step_of_the_tables_own

### Requirement: One step for an item at a time, at the head it was decided for
Before it carries out a step, `step_run.py run` SHALL claim it on the item's board, let the claim settle and read it back, and read the head again. It SHALL carry out nothing when another run wrote the key since the step was decided, when the claim is no longer its own, or when the head is another one or cannot be read; then the board SHALL say what it said before the claim. A board edited by hand SHALL be left as it is, with no step carried out.

#### Scenario: Two events of the same item at once
- **WHEN** two runs decide on the same step before either has claimed it
- **THEN** one carries it out, and the other says that another run has it
- **TEST** tests/workflows/test_table_one_step.py::test_c13_two_that_read_before_either_claims_carry_out_one_step

#### Scenario: The claim is written over
- **WHEN** another run's claim takes its place while it settles
- **THEN** the first one carries out nothing
- **TEST** tests/workflows/test_table_one_step.py::test_c13_a_claim_written_over_while_it_settles_is_lost

#### Scenario: The head moved
- **WHEN** the head moves after the step was decided, or cannot be read again
- **THEN** nothing is carried out, nobody is asked, and it does not count as a try
- **TEST** tests/workflows/test_table_one_step.py::test_c13_a_head_that_moved_or_was_not_read_carries_out_none
- **TEST** tests/workflows/test_table_one_step.py::test_c13_nobody_is_asked_of_a_head_that_moved

#### Scenario: A person edited the board
- **WHEN** the board's state was changed by hand, before the run or during it
- **THEN** nothing is written on it and nothing is carried out
- **TEST** tests/workflows/test_table_one_step.py::test_c13_a_board_edited_by_hand_is_left_alone

### Requirement: The table is one of the engine's controls
A change to the table, to the script that carries its step out, to the facts, to their boundary or to the longest times SHALL be judged at its merge as a change to the engine's controls: the second review is asked for it by name.

#### Scenario: One of them changes alone
- **WHEN** a pull request changes one of those files and widens nothing
- **THEN** the merge decision asks the second review for that file as a control
- **TEST** tests/workflows/test_controls_own_owners.py::test_c14_a_change_to_one_of_them_is_judged_as_a_change_to_a_control
