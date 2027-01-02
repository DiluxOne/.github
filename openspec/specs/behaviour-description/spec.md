# behaviour-description

## Purpose

What a repository says of how it behaves stays true: a pull request that changes a behaviour changes the requirement that describes it, so the next change starts from a description that holds. Each requirement names the tests that prove it. `scripts/openspec.py check` asks both, in the conventions check and in the local review, and its `validate` runs OpenSpec's own validator. Its `merge` keeps what two pull requests wrote of the same description when the autopilot brings a branch in step with main.

## Requirements

### Requirement: A described behaviour changes with its description
A pull request that changes a behaviour a requirement of `openspec/specs/` describes SHALL change that requirement too; when it does not, the check SHALL give an error that names it. A requirement is one whose behaviour changed when the block of a test it names changed, not merely that test's file; when no such test changed and no requirement did, the ones that name a changed file are named.

#### Scenario: The requirement is left as it was
- **GIVEN** a requirement whose scenario names a test
- **WHEN** a pull request changes the code and that test, and leaves the requirement as it was
- **THEN** the check gives an error that names the requirement
- **TEST** tests/workflows/test_openspec_check.py::test_c2_a_described_behaviour_left_as_it_was_fails_and_is_named

#### Scenario: The requirement changes with the code
- **WHEN** the pull request also changes what the requirement says
- **THEN** the check passes
- **TEST** tests/workflows/test_openspec_check.py::test_c2_with_its_description_changed_it_passes

#### Scenario: Another requirement changes
- **WHEN** the pull request changes another requirement and not the one whose test it changed
- **THEN** the check gives an error that names the one it left
- **TEST** tests/workflows/test_openspec_check.py::test_c2_another_requirement_changed_does_not_answer_for_it

#### Scenario: Nothing describes the behaviour yet
- **WHEN** no requirement names what the pull request changes
- **THEN** the error says how to add one
- **TEST** tests/workflows/test_openspec_check.py::test_c2_a_behaviour_nothing_describes_says_how_to_describe_it

### Requirement: Every scenario names tests that are there
Each scenario of a requirement a pull request adds or changes SHALL name at least one test on a line `- **TEST** <file>::<name>`, whose file is a path from the repository's root, present at the head, and has the name as plain text. A requirement with no scenario, a scenario with no such line and a test that is not there SHALL each be an error, whatever other files changed. A requirement the pull request leaves as it was is asked nothing.

#### Scenario: The test does not exist
- **WHEN** a scenario names a test whose file is not at the head, or whose name is not in that file
- **THEN** the check gives an error that names the scenario and the test
- **TEST** tests/workflows/test_openspec_check.py::test_c4_a_scenario_that_names_a_test_that_is_not_there_fails_naming_both

#### Scenario: The path is not one from the root
- **WHEN** the file is absolute, has a `.` or `..` part, or is larger than the check reads
- **THEN** the check gives an error, and never takes the test as found
- **TEST** tests/workflows/test_openspec_check.py::test_c4_a_test_is_a_path_from_the_root_and_a_text_of_that_file

#### Scenario: No test is named
- **WHEN** a scenario has no line of that form, or a requirement has no scenario
- **THEN** the check gives an error that shows the form of the line
- **TEST** tests/workflows/test_openspec_check.py::test_c4_a_scenario_with_no_test_line_and_a_requirement_with_no_scenario

#### Scenario: Only the description changed
- **WHEN** a pull request changes nothing but `openspec/`
- **THEN** its requirements are asked the same
- **TEST** tests/workflows/test_openspec_check.py::test_c4_it_is_asked_when_only_the_description_changed

### Requirement: A requirement is named by what the product does
The name of a requirement a pull request adds or changes SHALL hold no issue number (`#12`, `issue 12`, a link to one) and no criterion id (`C1`, `criterion 1`): the check SHALL give an error that names it. The name of a scenario is not read, and no line of the description answers for a name.

#### Scenario: Named by an issue or a criterion
- **WHEN** a requirement is named by an issue's number or a criterion's id
- **THEN** the check refuses it, and says to name it by what the product does
- **TEST** tests/workflows/test_openspec_check.py::test_c10_a_requirement_named_by_an_issue_or_a_criterion_is_refused

#### Scenario: A number of the product's own
- **WHEN** the name has a number or a word that is neither, as "It greets 12 people at once"
- **THEN** it is taken
- **TEST** tests/workflows/test_openspec_check.py::test_c10_a_name_that_lasts_is_taken

### Requirement: A requirement changes with one of its tests
A pull request that adds or changes a requirement SHALL touch at least one of the tests it names: the block of the test, or its file where the name is plain text with no block. When it touches none, the check SHALL give an error, unless a line `Behaviour: corrected "<requirement>", <what the code does>` under What changes names that requirement.

#### Scenario: The description was wrong
- **WHEN** the requirement changes, none of its tests does, and a `corrected` line names it
- **THEN** the check passes; without that line, or with one that names another requirement, it gives an error
- **TEST** tests/workflows/test_openspec_check.py::test_c4_one_of_its_tests_is_touched_or_a_corrected_line_names_it

#### Scenario: A corrected line and a test that is not there
- **WHEN** a `corrected` line names a requirement whose test does not exist
- **THEN** the test is still an error
- **TEST** tests/workflows/test_openspec_check.py::test_c4_a_corrected_line_never_answers_for_a_test_that_is_not_there

### Requirement: A change that alters no behaviour is asked for nothing
A pull request that alters no behaviour SHALL be asked nothing of `openspec/`: with no line at all when every file it touches is one no behaviour comes from (`policy/behaviour.yml`), and otherwise when a line of its description's What changes says why, `Behaviour: none, <reason>`. A path in no list of that file SHALL count as behaviour. A requirement or a scenario that is gone is asked for all the same, whatever files changed.

#### Scenario: The pull request says why
- **WHEN** a pull request changes code and says `Behaviour: none, <reason>` under What changes
- **THEN** nothing is asked of `openspec/`, and the check repeats the reason
- **TEST** tests/workflows/test_openspec_check.py::test_c3_a_change_that_alters_no_behaviour_says_why_and_is_asked_nothing

#### Scenario: A line that gives no reason
- **WHEN** the line has no reason, or stands in a comment, a code fence or another section
- **THEN** it is no line, and the check asks as if it were not there
- **TEST** tests/workflows/test_openspec_check.py::test_c3_the_line_counts_only_with_its_reason_and_in_what_changes

#### Scenario: Only files no behaviour comes from
- **WHEN** a pull request touches only tests, documentation, images, licences, lock files, translations or issue forms
- **THEN** nothing is asked
- **TEST** tests/workflows/test_openspec_check.py::test_c3_what_no_behaviour_comes_from_asks_for_nothing

#### Scenario: A workflow
- **WHEN** a pull request changes a workflow
- **THEN** it counts as behaviour in the organisation's central repository, and as plain CI in any other
- **TEST** tests/workflows/test_openspec_check.py::test_c3_a_workflow_is_the_product_only_in_the_central_repository

### Requirement: Nothing described goes in silence
When a requirement of the merge base is in no description at the head, or a scenario is gone from a requirement that stays and did not move to another, the check SHALL give an error that names it, whatever files changed, unless a line `Behaviour: removed "<requirement or scenario>", <why>` under What changes names it. The line of a requirement answers for its scenarios. A requirement that is renamed is one that went and one that came.

#### Scenario: A requirement is gone
- **WHEN** a pull request takes a requirement out of `openspec/`, and no `removed` line names it
- **THEN** the check gives an error that names it and the line that answers for it; with that line, it passes
- **TEST** tests/workflows/test_openspec_check.py::test_removed_a_requirement_gone_is_an_error_unless_a_line_names_it
- **TEST** tests/workflows/test_openspec_check.py::test_removed_a_requirement_renamed_says_what_became_of_the_old_name

#### Scenario: A scenario of a requirement that stays is gone
- **WHEN** a requirement loses a scenario
- **THEN** the check gives an error that names both, unless a `removed` line names the scenario or its requirement
- **TEST** tests/workflows/test_openspec_check.py::test_removed_a_scenario_gone_is_an_error_unless_a_line_names_it_or_its_requirement

#### Scenario: It only moved
- **WHEN** a requirement moves to another description, or a scenario to another requirement
- **THEN** nothing is asked of it
- **TEST** tests/workflows/test_openspec_check.py::test_removed_what_only_moved_is_not_gone

#### Scenario: A merge of main dropped it
- **WHEN** a branch merges main and leaves out a requirement main had
- **THEN** the check names it, as one this pull request takes out
- **TEST** tests/workflows/test_openspec_check.py::test_removed_what_a_merge_of_main_dropped_is_named

### Requirement: A merge of main keeps what both sides described
When the autopilot merges main into a branch and git leaves a description, `openspec/specs/<capability>/spec.md`, in conflict, it SHALL merge it by requirement and scenario, never by line: what one side alone added, changed or took out is kept, and no requirement is there twice. Only what both sides changed differently, or one took out and the other changed, SHALL be left to the agent, named, with main's text for it and everything else merged saved in `.dx-io/merged/`. Any other file is merged as it was.

#### Scenario: Two pull requests touch the same description
- **GIVEN** a pull request that added to a description and is merged
- **WHEN** a second one, which touched the same description, is brought in step with main
- **THEN** it keeps what the first one wrote, and its own
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_both_add_a_requirement_and_both_stay
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_a_scenario_main_added_stays_in_its_own_requirement

#### Scenario: Both changed the same scenario
- **WHEN** both sides reword the same scenario, each its own way
- **THEN** the branch stays as it was, the scenario is named, and the agent is told to keep what main has and work the branch's own change into it
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_both_reword_the_same_scenario_and_it_is_left_named
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_both_conflict_notes_say_to_keep_what_main_has

#### Scenario: Another file is in conflict
- **WHEN** the description merges whole and another file does not
- **THEN** the merged description is saved for the agent, who makes the merge again
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_a_description_merged_whole_beside_another_conflict_is_saved

#### Scenario: A side has no text to merge
- **WHEN** one side deleted the description, or it is a link or no text
- **THEN** it is left whole to the agent
- **TEST** tests/workflows/test_openspec_autopilot.py::test_c7_what_cannot_be_merged_by_requirement_is_left_whole

### Requirement: A none answers for a changed test by naming its requirement
When the test of a described requirement changed, a `none` line that quotes that requirement SHALL answer for it; one that quotes no requirement SHALL leave a warning that names it, never an error, and one that quotes another requirement SHALL leave the error.

#### Scenario: The line quotes nothing
- **WHEN** the test of a requirement changed and the line gives only a reason
- **THEN** the check gives a warning that names the requirement and the form that answers for it
- **TEST** tests/workflows/test_openspec_check.py::test_c3_a_none_that_hides_a_changed_test_is_a_warning_that_names_the_requirement

#### Scenario: The line quotes the requirement
- **WHEN** the line quotes the requirement whose test changed
- **THEN** nothing is asked of that one, and any other whose test changed is still an error
- **TEST** tests/workflows/test_openspec_check.py::test_c3_a_none_that_quotes_a_requirement_answers_for_that_one

### Requirement: What an agent follows is behaviour, never documentation
A change to a file an agent or the review follows (AGENTS.md, CLAUDE.md, a rule, a `.claude/` agent, command or skill, a review profile, a page of `docs/` read as rules, and the files the pack of the repository's kind names in `instructions:`) SHALL count as a change of behaviour, whatever its format and whatever the pull request's title says.

#### Scenario: A docs title on a rule
- **WHEN** a pull request titled `docs` changes a rule and no requirement
- **THEN** the check gives an error that says the file is what an agent follows, not documentation
- **TEST** tests/workflows/test_openspec_check.py::test_c9_a_rule_an_agent_follows_is_behaviour_whatever_the_title_says

#### Scenario: A skill of a plugin for coding agents
- **WHEN** a repository of the kind `ai-agent-plugin` changes one of its skills
- **THEN** it counts as behaviour, by the kind's own list
- **TEST** tests/workflows/test_openspec_check.py::test_c9_a_kind_says_which_of_its_files_an_agent_follows

#### Scenario: Other documentation
- **WHEN** a pull request changes a guide no agent follows
- **THEN** nothing is asked
- **TEST** tests/workflows/test_openspec_check.py::test_c9_documentation_nobody_follows_stays_documentation

### Requirement: The setting says whether an error fails
Where `behaviour-description` is `required` an error of the check SHALL fail the conventions check; while it is `warn` it SHALL be a warning and the check SHALL pass. The value is the repository's in `repos.yml`, else the organisation's in `org.yml`, and any other value is an error.

#### Scenario: It is required
- **WHEN** the check gives an error in a repository where the setting is `required`
- **THEN** the conventions check fails, and keeps the error for the autopilot's fix round
- **TEST** tests/workflows/test_openspec_check.py::test_c2_the_conventions_check_fails_it_where_it_is_required

#### Scenario: It is warn
- **WHEN** the setting is `warn`, or not set
- **THEN** the error is a warning and the conventions check passes
- **TEST** tests/workflows/test_openspec_check.py::test_c2_while_the_setting_is_warn_it_is_a_warning

#### Scenario: Whose value is in force
- **WHEN** a repository's entry in `repos.yml` sets it
- **THEN** that value wins over the organisation's
- **TEST** tests/workflows/test_openspec_check.py::test_mode_is_the_repositorys_else_the_organisations

### Requirement: A check that cannot run is never a pass
When the check cannot read the commits or a description, or run the validator, it SHALL say so as it says an error, never as a change that is well described.

#### Scenario: A description too large to read
- **WHEN** a description is larger than the check reads, or a commit is not there
- **THEN** the check ends as one that could not run, which fails where the setting is `required`
- **TEST** tests/workflows/test_openspec_check.py::test_c2_a_check_that_cannot_run_is_never_a_pass

#### Scenario: The validator could not run
- **WHEN** npm or Node is missing, the install fails, the time runs out or the report is not one it knows
- **THEN** the check says the description could not be validated, never that it is invalid
- **TEST** tests/workflows/test_openspec_check.py::test_c8_a_validator_that_could_not_run_is_never_an_invalid_description_nor_a_pass

### Requirement: A description that changes passes OpenSpec's own validator
When a pull request changes `openspec/`, the conventions check SHALL run OpenSpec's validator with `--strict` on the description at the head, and each message of the validator SHALL be an error. The version is the one `scripts/openspec/` pins. A repository that describes nothing is asked nothing, and nothing is installed for it.

#### Scenario: This engine's own description
- **WHEN** the validator runs on a repository this engine describes, its own included
- **THEN** it passes
- **TEST** tests/workflows/test_openspec_check.py::test_c8_this_repositorys_description_goes_through_the_validator
- **TEST** tests/workflows/test_openspec_check.py::test_c8_the_validator_is_pinned_and_the_workflows_run_it

#### Scenario: The validator refuses it
- **WHEN** the validator reports a description or a change as not valid
- **THEN** each of its messages is said with the file it is about, a few of them, the rest counted
- **TEST** tests/workflows/test_openspec_check.py::test_c8_an_invalid_description_is_said_with_the_validators_messages

#### Scenario: The description did not change
- **WHEN** the pull request leaves `openspec/` as it was, or is Dependabot's
- **THEN** the conventions check does not run the validator
- **TEST** tests/workflows/test_openspec_check.py::test_c8_the_conventions_check_installs_nothing_when_it_did_not

### Requirement: The validator reads a copy and gets nothing of the job
The validator SHALL run on a copy of the head's files, in a temporary folder that goes when it ends, with a time limit and an environment that holds no variable of the job but the path and, for its install, the proxy and certificates. A path that would leave the copy, a link where the description is, and more files than the check reads SHALL be refused before anything is installed.

#### Scenario: A job with a token
- **WHEN** the job has tokens and settings in its environment
- **THEN** neither the install nor the validator gets them
- **TEST** tests/workflows/test_openspec_check.py::test_c8_the_validator_gets_nothing_of_the_job

#### Scenario: A path with two dots
- **WHEN** the head has a file whose path leaves the folder, or a link in place of a description
- **THEN** nothing is installed, and the check says it could not run
- **TEST** tests/workflows/test_openspec_check.py::test_c8_a_path_that_leaves_the_copy_and_a_link_are_refused
