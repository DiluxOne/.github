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
