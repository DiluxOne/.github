# next-step

## Purpose

What is to be done next for an issue or a pull request is one answer, read from what it is now: `scripts/step_table.py` gives it from the item's facts (`scripts/facts.py`) with one table, so a new case is a row of that table, never one more pass that remembers what it tried. Each repository's `decision-engine` says whose step is carried out: today's passes', by default; theirs with the table's written beside them where the two differ, at `compare`; or the table's, by `scripts/step_run.py`, at `table`.

## Requirements

### Requirement: The step comes from the item's facts alone
`decide(facts, waits, steps, now, engine)` SHALL give the one next step of an item: the step of the first row of its kind in `ROWS` whose facts all answer as the row asks, and, for a round, why. It SHALL read nothing but what it is given, and write nothing.

#### Scenario: The state of a known bug
- **GIVEN** the state of a bug recorded in `tests/table/bugs.yml`, whose facts tell it from any other's
- **WHEN** the table is asked
- **THEN** it gives the step that bug's fix gives, or the one its report expected
- **TEST** tests/workflows/test_table_bugs.py::test_c1_the_table_gives_the_step_the_bugs_fix_gives

#### Scenario: A bug is a job's own
- **GIVEN** a bug of `tests/table/bugs.yml` about what a job tries again inside its run
- **WHEN** the file is read
- **THEN** the entry says in `job` why its state is no item's, with neither facts nor a step, and no entry but the four that are may say so
- **TEST** tests/workflows/test_table_bugs.py::test_c2_a_jobs_own_retry_says_it_is_no_items_state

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

#### Scenario: The issue of a pull request is not accepted
- **GIVEN** a pull request of the autopilot's in any state, whose issue cannot be told, is closed or is not accepted by somebody who decides
- **WHEN** the table is asked
- **THEN** the step is a wait for that, and nothing is done on it
- **TEST** tests/workflows/test_table_waits.py::test_c2_nothing_is_done_on_the_autopilots_own_before_its_issue_is_accepted

#### Scenario: The delegated lane accepted a sub-issue
- **GIVEN** a sub-issue with no `accepted` label and no decision of a lane on the receipts, whose PRD's newest seal is the delegated lane's, in its own words
- **WHEN** its facts are read
- **THEN** it is accepted, by that lane and since that seal, while its PRD is the one sealed; with its PRD changed, or a seal in any other words, its acceptance is `pending`
- **TEST** tests/workflows/test_facts_shape.py::test_a_sub_issue_the_delegated_lane_sealed_is_accepted_by_it
- **TEST** tests/repro/test_issue_2085.py::test_a_sub_issue_the_delegated_lane_accepted_is_accepted_not_pending

#### Scenario: A split parent has every part closed
- **GIVEN** an issue the engine split into parts, with none of them open
- **WHEN** the table is asked
- **THEN** the step is none once every part merged or was dropped, or a wait for its split, and never a start
- **TEST** tests/workflows/test_table_waits.py::test_c6_a_split_parent_never_starts_whole_again
- **TEST** tests/workflows/test_table_waits.py::test_c6_the_facts_of_a_split_parent_give_no_start

#### Scenario: Asked twice of the same facts
- **WHEN** the same facts are given again, with no file, clock or GitHub to read
- **THEN** the answer is the same
- **TEST** tests/workflows/test_table_waits.py::test_c2_the_decision_reads_no_clock_no_file_and_no_github

### Requirement: An answer that did not come is never taken for a no
When a fact the step depends on is `pending` or `unknown`, is not in the file, or says something the table does not know, the step SHALL be a wait that names that fact and since when, until that wait's longest time (`policy/waits.yml`). A merge decision that ended in a wait (`pending`, with the value `wait`) did come, and only another decision changes it: once nothing before the decision holds the pull request, the step SHALL be to decide again, at once and one time while the head and the facts say the same.

#### Scenario: A fact of the row did not come
- **GIVEN** an item a row of the table answers for
- **WHEN** any of the facts that row declares is `pending` or `unknown`, alone or with others
- **THEN** the step is a wait that names it
- **TEST** tests/workflows/test_table_waits.py::test_c2_an_answer_that_did_not_come_is_a_wait_that_names_it

#### Scenario: Any fact of the item did not come
- **WHEN** a fact is `pending` or `unknown`, whether the row declares it or not
- **THEN** the step is the one it was, or a wait for that fact, never a third
- **TEST** tests/workflows/test_table_waits.py::test_c2_no_answer_missing_anywhere_ever_gives_another_step

#### Scenario: The merge decision ended in a wait
- **GIVEN** a green pull request of the autopilot, its review and its verdict in, whose merge decision at its head ended in a wait for a check that has passed since
- **WHEN** the table is asked
- **THEN** the step is to decide again, at once; with the same answer after it, it waits the longest time of that step, and then a person is asked once
- **TEST** tests/repro/test_issue_2113.py::test_a_green_pull_request_whose_decision_waited_for_a_passed_check_is_decided_again
- **TEST** tests/workflows/test_table_past_longest.py::test_a_decision_that_ended_in_a_wait_is_taken_again_at_once_and_only_once

#### Scenario: What the merge decision waited for is not over
- **GIVEN** a merge decision that ended in a wait
- **WHEN** a check still runs or failed, the review or the verdict is not in, or a round works on the pull request
- **THEN** the step is the one for that, never to decide again
- **TEST** tests/workflows/test_table_past_longest.py::test_a_decision_that_ended_in_a_wait_comes_after_what_it_may_wait_for

#### Scenario: The merge decision is not made yet
- **WHEN** no merge decision ended at the head, it waits on another repository, or how it ended could not be read
- **THEN** the step is a wait for it, until its longest time
- **TEST** tests/repro/test_issue_2113.py::test_a_green_pull_request_with_no_decision_at_its_head_yet_waits
- **TEST** tests/workflows/test_table_past_longest.py::test_a_decision_that_did_not_end_in_a_wait_is_waited_for

#### Scenario: GitHub refuses a read, or its answer cannot be parsed
- **GIVEN** an item, or the item it names (its issue, who holds the core, Dependabot's pull request), whose read fails in part or whole
- **WHEN** its facts are read
- **THEN** each fact that rests on it is `unknown`, with why, and every other one says what it said
- **TEST** tests/workflows/test_facts_next_step.py::test_c3_a_new_fact_that_was_not_read_is_unknown_with_why_never_no
- **TEST** tests/workflows/test_facts_next_step.py::test_c3_what_an_item_names_and_was_not_read_is_unknown

#### Scenario: The default branch has more checks than one page
- **GIVEN** a pull request with a red check, and a default branch whose head has more than 100 checks
- **WHEN** its facts are read
- **THEN** `main_red` is told from all of them, page after page, and is `unknown`, with why, when a page fails, the branch moved meanwhile, or there are more than are ever read
- **TEST** tests/workflows/test_facts_next_step.py::test_a_new_fact_says_what_the_item_is_alone_and_in_its_repository
- **TEST** tests/workflows/test_facts_next_step.py::test_a_default_branch_that_moved_between_two_pages_is_unknown_never_of_two_commits
- **TEST** tests/workflows/test_facts_next_step.py::test_a_page_of_the_default_branchs_checks_that_fails_is_unknown_with_why
- **TEST** tests/workflows/test_facts_next_step.py::test_more_checks_there_than_are_ever_read_are_unknown_never_a_no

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

#### Scenario: A round for a conflict works on it
- **GIVEN** a round started for a conflict less than three hours ago (`tried:` in `policy/waits.yml`)
- **WHEN** the table is asked
- **THEN** it waits, and asks no person, while a merge state GitHub does not give has only its 15 minutes
- **TEST** tests/workflows/test_table_past_longest.py::test_c7_a_round_for_a_conflict_has_the_time_a_round_takes

#### Scenario: The engine's own stop no longer stands
- **GIVEN** `needs-human` that the engine added, for a rule of an older engine, GitHub's API limit or a set-up, or that somebody who decides answered since
- **WHEN** the table is asked
- **THEN** the item's other facts give the step, while a label a person added, or a stop that stands or could not be told, is a wait
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_a_stop_holds_the_item_only_while_it_stands

#### Scenario: A limit stopped a job
- **WHEN** the model's or GitHub's limit has reset for the longest time of that fact
- **THEN** the step is the one of the job it stopped
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_a_limit_counts_from_its_reset_and_runs_the_job_it_stopped

#### Scenario: Something changed
- **WHEN** the head moved, or a fact says something else, after a step was tried or a person was asked
- **THEN** the table starts again from the row's own step
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_what_changed_since_starts_again

#### Scenario: A newer engine asks
- **GIVEN** a step tried at this head, with the same facts, by another commit of the engine
- **WHEN** the table is asked under a newer one
- **THEN** that step may be given again, and a person already asked about those facts is not asked again
- **TEST** tests/workflows/test_table_past_longest.py::test_c5_a_step_an_older_engine_tried_is_tried_again_under_a_newer_one
- **TEST** tests/workflows/test_table_past_longest.py::test_c5_a_newer_engine_asks_nobody_the_same_again

#### Scenario: A round only counted itself
- **WHEN** what changed since a step is how many runs or rounds are done, with one still left
- **THEN** the step is one tried, and the table gives the next
- **TEST** tests/workflows/test_table_past_longest.py::test_c9_how_many_rounds_are_done_starts_nothing_again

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

### Requirement: A fact that could not be told has a longest time of its own
A fact that is `unknown` SHALL be waited for its time in `unread:` of `policy/waits.yml`, where it has one, in place of its own longest time.

#### Scenario: Whether its red check is red on the default branch too could not be told
- **GIVEN** a pull request with a red check, whose `main_red` is `unknown`
- **WHEN** 180 minutes went by (`unread:` in `policy/waits.yml`)
- **THEN** a person is asked, once, while a check that is red on the default branch too, or still runs there, is waited for as long as it takes
- **TEST** tests/workflows/test_table_past_longest.py::test_a_main_red_that_could_not_be_told_is_waited_for_only_so_long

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
`decision-engine`, in a repository's entry of `repos.yml`, SHALL be `today` when absent. The configuration's check SHALL take `today`, `compare` and `table` and refuse any other value; a value it did not refuse and that is not known SHALL count as `today`, with a warning. Where it is not `table`, the script that carries out the table's step SHALL read and carry out nothing.

#### Scenario: The setting is read
- **WHEN** an entry has no value, one of the three, or another
- **THEN** it is `today`, that one, or `today` with a warning
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_setting_is_today_unless_the_entry_says

#### Scenario: The setting is checked
- **WHEN** a repository's entry says a word that is none of them
- **THEN** the check fails and names the repository
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_check_takes_the_three_values_and_no_other

#### Scenario: The carrier is asked where the table does not decide
- **WHEN** `step_run.py run` or `sweep` is called for a repository at `today` or `compare`
- **THEN** it says so, and GitHub is not called
- **TEST** tests/workflows/test_table_compare.py::test_c4_the_carrier_does_nothing_where_the_table_does_not_decide
- **TEST** tests/workflows/test_table_one_step.py::test_the_sweep_carries_out_nothing_where_the_table_does_not_decide

### Requirement: Where the table decides, its step is the one carried out
In a repository whose `decision-engine` is `table`, the hourly sweep, the review's end, the merge decision, the merge queue's drop, the acceptance's guard and `autopilot.py next-step` SHALL carry out, or answer, the table's step. None of the passes `tests/table/retired.yml` names SHALL run there, and none of the board keys it names SHALL be given a value, whoever asks; a list that cannot be read SHALL fail what reads it. What is no step of an item SHALL stay as it is in any other repository.

#### Scenario: The sweep runs there
- **WHEN** the hourly sweep runs on a repository at `table`
- **THEN** each open item that has a step gets it, and each retired pass says that it is refused, with nothing read nor written
- **TEST** tests/workflows/test_table_switch.py::test_c5_each_of_the_ten_is_refused_and_reads_nothing
- **TEST** tests/workflows/test_table_switch.py::test_c5_the_sweep_carries_out_the_tables_step_once_after_what_it_orders

#### Scenario: A function of a retired pass carries the step
- **WHEN** it notes on the board that it tried
- **THEN** that key is left out, and a value from before the switch may still be taken off
- **TEST** tests/workflows/test_table_switch.py::test_c5_the_functions_the_table_reuses_leave_none_either
- **TEST** tests/workflows/test_table_switch.py::test_c5_a_field_from_before_the_switch_may_still_come_off

#### Scenario: A job of the pull request's own pipeline asks
- **WHEN** the review's end or the merge decision asks for the step
- **THEN** only the steps its token may carry are carried out, any other is left to the sweep and is no try, and the pipeline's own jobs that still run are not waited for, a red one always being counted
- **TEST** tests/workflows/test_table_one_step.py::test_the_pipelines_own_jobs_that_run_are_not_waited_for
- **TEST** tests/workflows/test_table_one_step.py::test_a_red_one_always_counts

#### Scenario: The merge decision says yes
- **WHEN** G7 decides that the pull request merges
- **THEN** the board says so at that head, and the table's own step merges it
- **TEST** tests/workflows/test_table_switch.py::test_c5_a_yes_of_the_merge_decision_is_recorded_then_the_step_is_carried_out

#### Scenario: The board was written before the switch
- **GIVEN** a board that holds what today's passes remembered of its head
- **WHEN** the sweep runs
- **THEN** the step comes from the facts, and nobody is asked again for something already asked or answered
- **TEST** tests/workflows/test_table_flow.py::test_c6_its_step_comes_from_its_facts_whatever_was_tried_before
- **TEST** tests/workflows/test_table_flow.py::test_c6_once_answered_it_goes_on_and_nobody_is_asked_again

#### Scenario: The merge decision lacked a review
- **WHEN** it refused for a second review that is not there, or a description changed after the review
- **THEN** the review is asked for once, in the place of the same decision again
- **TEST** tests/workflows/test_table_flow.py::test_c6_a_decision_that_lacked_a_review_gets_it_once_and_nobody_is_asked_to_merge

#### Scenario: The run a step asked for asks what to do
- **WHEN** `autopilot.py next-step` is given the item in `STEP_ITEM`
- **THEN** it answers the table's step for it, and today's answer for what no fact says
- **TEST** tests/workflows/test_table_flow.py::test_c6_the_run_it_asked_for_is_told_the_same_step
- **TEST** tests/workflows/test_table_flow.py::test_c6_what_no_fact_says_keeps_todays_answer

#### Scenario: It is turned back
- **WHEN** the repository's entry says `today` again
- **THEN** the next event is decided by today's code, as where the table never decided
- **TEST** tests/workflows/test_table_switch.py::test_c12_the_sweep_takes_todays_step_whatever_the_table_left_on_the_board
- **TEST** tests/workflows/test_table_switch.py::test_c12_each_of_the_ten_runs_again

### Requirement: A step taken over a stop that is over takes the stop off
Where the table decides and the engine's own stop no longer stands, the step carried out SHALL take `needs-human` off and the stop's record off the board, and SHALL put both back when it fails. A stop somebody who decides answered SHALL give its label up only to a run, and the answer SHALL reach that run, one asked for after a failure too. The label of a question the table itself asked SHALL stay until it is answered, a person takes it off or the head or the engine is another.

#### Scenario: An older engine stopped it
- **WHEN** the sweep carries out the step of a pull request whose stop was for a rule of an older engine
- **THEN** the label is off as the step is carried out, and back on when it could not be
- **TEST** tests/workflows/test_table_flow.py::test_c6_a_stop_of_an_older_engine_is_decided_again_with_its_label_off
- **TEST** tests/workflows/test_table_flow.py::test_c6_that_step_fails_and_the_stop_is_as_it_was

#### Scenario: The event of an answer was lost
- **WHEN** somebody who decides answered a stop, and no run came of it
- **THEN** the sweep asks for the run, which reads the answer
- **TEST** tests/workflows/test_table_flow.py::test_c6_an_answer_whose_event_was_lost_gets_its_round
- **TEST** tests/workflows/test_table_flow.py::test_c6_an_answer_on_an_issue_starts_it
- **TEST** tests/workflows/test_table_flow.py::test_c6_an_answer_stays_said_while_another_step_is_taken

#### Scenario: The table's own question is on an item that was stopped before
- **WHEN** what is left of an older stop says that it is over
- **THEN** the question's label stays, and nobody is asked again
- **TEST** tests/workflows/test_table_flow.py::test_c6_a_question_holds_whatever_older_stops_left
- **TEST** tests/workflows/test_table_flow.py::test_c6_a_question_over_a_stop_that_is_over_is_asked_once

### Requirement: A step waits for what no fact says
Where the table decides, a step SHALL not be carried out, SHALL not count as a try and SHALL ask nobody while the pull request's issue is not accepted by who decides, or that could not be read; while a person claimed that issue or was asked there; while a run of that issue is queued or in progress; while no place is left to start one; or while another pass has the issue's start. Bringing a branch up to date SHALL wait for the acceptance as the table asks, and for no claim nor question there.

#### Scenario: Who accepted the issue could not be read
- **WHEN** an `accepted` was added and who added it could not be read
- **THEN** the label stays, nothing starts and nothing of the issue merges, and a later sweep reads it again
- **TEST** tests/workflows/test_table_unread_adder.py::test_c3_the_guard_keeps_the_label_when_the_adder_could_not_be_read
- **TEST** tests/workflows/test_table_unread_adder.py::test_c3_nothing_starts_until_it_is_read_then_the_sweep_seals_and_starts
- **TEST** tests/workflows/test_table_unread_adder.py::test_c3_nothing_of_it_merges_until_it_is_read
- **TEST** tests/workflows/test_table_unread_adder.py::test_c3_no_round_no_question_and_no_new_head_of_it_either
- **TEST** tests/workflows/test_table_unread_adder.py::test_c3_nor_what_the_table_tries_before_it_asks_for_the_acceptance

#### Scenario: A run of the issue is in progress
- **WHEN** the step would ask for another run, or touch the branch
- **THEN** it waits for the run to end
- **TEST** tests/workflows/test_table_one_step.py::test_nothing_touches_the_branch_while_a_run_of_its_issue_is_in_progress

#### Scenario: No place is left
- **WHEN** the autopilot's runs in use fill the caps of `autopilot-capacity`, those the same sweep started counted
- **THEN** the start waits
- **TEST** tests/workflows/test_table_one_step.py::test_a_start_waits_for_a_place_and_one_sweep_counts_those_it_started

### Requirement: A start waits until the issue's dependencies are settled
Where the table decides, an issue SHALL not be started, its start SHALL not count as a try and nobody SHALL be asked while its dependencies are not settled: one that could not be written as GitHub's relation, a relation that is not the sealed one, a blocker closed and not done, or any of them unread.

#### Scenario: A dependency could not be written or guarded
- **WHEN** the sweep could not write an issue's dependency as GitHub's relation, or could not put back the sealed one
- **THEN** the issue is not started, in that sweep or in a later one, until it is settled
- **TEST** tests/workflows/test_table_flow.py::test_a_relation_that_could_not_be_written_starts_nothing_in_the_same_sweep
- **TEST** tests/workflows/test_table_flow.py::test_a_relation_that_could_not_be_guarded_starts_nothing_in_the_same_sweep

#### Scenario: A blocker is closed and not done, or cannot be read
- **WHEN** a blocker is closed and its release is not out, or the issue's dependencies could not be read
- **THEN** the start waits
- **TEST** tests/workflows/test_table_one_step.py::test_a_start_waits_for_what_the_relations_reader_says
- **TEST** tests/workflows/test_table_one_step.py::test_a_start_waits_while_its_relation_cannot_be_read

#### Scenario: A blocker asks whoever decides
- **WHEN** a blocker ended in a way that only who decides can answer for, as a reverted one
- **THEN** the issue is started, and its run asks
- **TEST** tests/workflows/test_table_one_step.py::test_a_blocker_that_asks_who_decides_is_left_to_the_run_that_asks

### Requirement: A step taken three times with nothing changed is a person's
A step that failed SHALL be taken again by the next call of `step_run.py run`. At three times for the same head, facts and engine, or when the table has nothing left to try, a person SHALL be asked once: `needs-human`, and one comment that names what was tried, how many times and since when, and the fact that is missing. A question that could not be written SHALL count as not asked.

#### Scenario: The same step fails three times
- **WHEN** a step fails at each of three calls, and the facts say the same
- **THEN** the next call asks a person with what was tried, and the calls after it wait
- **TEST** tests/workflows/test_table_one_step.py::test_c7_a_step_that_fails_three_times_asks_a_person_once_with_what_was_tried

#### Scenario: Something changed in between
- **WHEN** the head, a fact or the engine is another one than those the three were for
- **THEN** the step is taken, and counts from one
- **TEST** tests/workflows/test_table_one_step.py::test_c7_what_changed_counts_from_one_again
- **TEST** tests/workflows/test_table_one_step.py::test_c7_what_an_older_engine_tried_is_tried_again_and_nobody_is_asked_twice

#### Scenario: The question is not written
- **WHEN** GitHub refuses the comment
- **THEN** the board says what it said before, and the next call asks
- **TEST** tests/workflows/test_table_one_step.py::test_c7_a_question_that_could_not_be_written_was_not_asked

#### Scenario: The step changes the facts it is for
- **WHEN** an empty commit started no run of a required workflow, GitHub did not start one at a sync's new head either, or the infrastructure failed a run again after its retries
- **THEN** a person is asked in the place of the same step at the new facts
- **TEST** tests/workflows/test_table_one_step.py::test_a_second_empty_commit_is_never_pushed
- **TEST** tests/workflows/test_table_one_step.py::test_a_syncs_branch_gets_one_new_head_for_a_workflow_github_does_not_start
- **TEST** tests/workflows/test_table_one_step.py::test_a_run_the_infrastructure_failed_starts_again_a_few_times_then_a_person_is_asked

#### Scenario: The steps of the table end
- **WHEN** each of the table's steps for a fact was carried out and nothing changed
- **THEN** the question names each one, in order
- **TEST** tests/workflows/test_table_one_step.py::test_c7_the_question_names_every_step_of_the_tables_own

### Requirement: One step for an item at a time, at the head it was decided for
Before it carries out a step, `step_run.py run` SHALL claim it on the item's board, read the claim back once it settled, and read the head again. It SHALL carry out nothing when another run has the claim, or when the head is another one or cannot be read, and that SHALL not count as a try. A board edited by hand SHALL be left as it is.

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
