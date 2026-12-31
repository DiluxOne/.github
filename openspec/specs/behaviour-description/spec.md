# behaviour-description

## Purpose

What a repository says of how it behaves stays true: a pull request that changes a behaviour changes the requirement that describes it, so the next change starts from a description that holds. `scripts/openspec.py check` asks it, in the conventions check and in the local review.

## Requirements

### Requirement: A described behaviour changes with its description
A pull request that changes a behaviour a requirement of `openspec/specs/` describes SHALL change that requirement too; when it does not, the check SHALL give an error that names it. A requirement is one whose behaviour changed when the block of a test it names changed, not merely that test's file; when no such test changed and no requirement did, the ones that name a changed file are named.

#### Scenario: The requirement is left as it was
- **GIVEN** a requirement whose scenario names a test
- **WHEN** a pull request changes the code and that test, and leaves the requirement as it was
- **THEN** the check gives an error that names the requirement
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_a_described_behaviour_left_as_it_was_fails_and_is_named`

#### Scenario: The requirement changes with the code
- **WHEN** the pull request also changes what the requirement says
- **THEN** the check passes
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_with_its_description_changed_it_passes`

#### Scenario: Another requirement changes
- **WHEN** the pull request changes another requirement and not the one whose test it changed
- **THEN** the check gives an error that names the one it left
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_another_requirement_changed_does_not_answer_for_it`

#### Scenario: Nothing describes the behaviour yet
- **WHEN** no requirement names what the pull request changes
- **THEN** the error says how to add one
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_a_behaviour_nothing_describes_says_how_to_describe_it`

### Requirement: A change that alters no behaviour is asked for nothing
A pull request that alters no behaviour SHALL be asked nothing of `openspec/`: with no line at all when every file it touches is one no behaviour comes from (`policy/behaviour.yml`), and otherwise when a line of its description's What changes says why, `Behaviour: none, <reason>`. A path in no list of that file SHALL count as behaviour.

#### Scenario: The pull request says why
- **WHEN** a pull request changes code and says `Behaviour: none, <reason>` under What changes
- **THEN** nothing is asked of `openspec/`, and the check repeats the reason
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_a_change_that_alters_no_behaviour_says_why_and_is_asked_nothing`

#### Scenario: A line that gives no reason
- **WHEN** the line has no reason, or stands in a comment, a code fence or another section
- **THEN** it is no line, and the check asks as if it were not there
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_the_line_counts_only_with_its_reason_and_in_what_changes`

#### Scenario: Only files no behaviour comes from
- **WHEN** a pull request touches only tests, documentation, images, licences, lock files, translations or issue forms
- **THEN** nothing is asked
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_what_no_behaviour_comes_from_asks_for_nothing`

#### Scenario: A workflow
- **WHEN** a pull request changes a workflow
- **THEN** it counts as behaviour in the organisation's central repository, and as plain CI in any other
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_a_workflow_is_the_product_only_in_the_central_repository`

### Requirement: A none answers for a changed test by naming its requirement
When the test of a described requirement changed, a `none` line that quotes that requirement SHALL answer for it; one that quotes no requirement SHALL leave a warning that names it, never an error, and one that quotes another requirement SHALL leave the error.

#### Scenario: The line quotes nothing
- **WHEN** the test of a requirement changed and the line gives only a reason
- **THEN** the check gives a warning that names the requirement and the form that answers for it
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_a_none_that_hides_a_changed_test_is_a_warning_that_names_the_requirement`

#### Scenario: The line quotes the requirement
- **WHEN** the line quotes the requirement whose test changed
- **THEN** nothing is asked of that one, and any other whose test changed is still an error
- **TEST** `tests/workflows/test_openspec_check.py` `test_c3_a_none_that_quotes_a_requirement_answers_for_that_one`

### Requirement: What an agent follows is behaviour, never documentation
A change to a file an agent or the review follows (AGENTS.md, CLAUDE.md, a rule, a `.claude/` agent, command or skill, a review profile, a page of `docs/` read as rules, and the files the pack of the repository's kind names in `instructions:`) SHALL count as a change of behaviour, whatever its format and whatever the pull request's title says.

#### Scenario: A docs title on a rule
- **WHEN** a pull request titled `docs` changes a rule and no requirement
- **THEN** the check gives an error that says the file is what an agent follows, not documentation
- **TEST** `tests/workflows/test_openspec_check.py` `test_c9_a_rule_an_agent_follows_is_behaviour_whatever_the_title_says`

#### Scenario: A skill of a plugin for coding agents
- **WHEN** a repository of the kind `ai-agent-plugin` changes one of its skills
- **THEN** it counts as behaviour, by the kind's own list
- **TEST** `tests/workflows/test_openspec_check.py` `test_c9_a_kind_says_which_of_its_files_an_agent_follows`

#### Scenario: Other documentation
- **WHEN** a pull request changes a guide no agent follows
- **THEN** nothing is asked
- **TEST** `tests/workflows/test_openspec_check.py` `test_c9_documentation_nobody_follows_stays_documentation`

### Requirement: The setting says whether an error fails
Where `behaviour-description` is `required` an error of the check SHALL fail the conventions check; while it is `warn` it SHALL be a warning and the check SHALL pass. The value is the repository's in `repos.yml`, else the organisation's in `org.yml`, and any other value is an error.

#### Scenario: It is required
- **WHEN** the check gives an error in a repository where the setting is `required`
- **THEN** the conventions check fails, and keeps the error for the autopilot's fix round
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_the_conventions_check_fails_it_where_it_is_required`

#### Scenario: It is warn
- **WHEN** the setting is `warn`, or not set
- **THEN** the error is a warning and the conventions check passes
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_while_the_setting_is_warn_it_is_a_warning`

#### Scenario: Whose value is in force
- **WHEN** a repository's entry in `repos.yml` sets it
- **THEN** that value wins over the organisation's
- **TEST** `tests/workflows/test_openspec_check.py` `test_mode_is_the_repositorys_else_the_organisations`

### Requirement: A check that cannot run is never a pass
When the check cannot read the commits or a description, it SHALL say so as it says an error, never as a change that is well described.

#### Scenario: A description too large to read
- **WHEN** a description is larger than the check reads, or a commit is not there
- **THEN** the check ends as one that could not run, which fails where the setting is `required`
- **TEST** `tests/workflows/test_openspec_check.py` `test_c2_a_check_that_cannot_run_is_never_a_pass`
