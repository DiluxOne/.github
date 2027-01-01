# required-checks

## Purpose

When the list of checks a repository's default branch requires (`required-checks` of its entry in `repos.yml`) is applied to it: the `adopt` job of `.github/workflows/org-adopt.yml`, on a push to `main` that changes `repos.yml`. What is written in the ruleset "own checks" is `scripts/sync-repos.py own-checks`'s.

## Requirements

### Requirement: A list a push adds or changes is applied by that push
On a push to `main`, the job SHALL run `sync-repos.py own-checks --repo NAME` once, and no other part of an adoption, for each repository listed before whose `required-checks` in `repos.yml` the push adds or changes, against the file at its `before` commit. One that fails SHALL NOT stop the next, and SHALL leave the run red.

#### Scenario: A list changed
- **GIVEN** a repository both commits list, adopted already
- **WHEN** the push changes its `required-checks`, or adds one where there was none
- **THEN** `own-checks` runs for it once, and nothing else of an adoption does
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c2_a_changed_list_is_applied_once_and_nothing_else
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c2_a_list_added_to_a_listed_repository_is_applied

#### Scenario: One of several fails
- **GIVEN** a push that changes two lists, or changes one and adds a repository
- **WHEN** the first `own-checks`, or the adoption, fails
- **THEN** the other list is still applied, and the run is red
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c2_one_that_fails_does_not_stop_the_next_and_the_run_is_red
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c2_a_failed_adoption_does_not_lose_the_changed_list

#### Scenario: A file that cannot be read
- **WHEN** `repos.yml` cannot be read at either commit
- **THEN** the step fails, and no list is taken as changed
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c2_a_repos_yml_that_cannot_be_read_fails_the_step

### Requirement: Nothing else is a changed list
The job SHALL run `own-checks` for no repository already listed whose `required-checks` the push leaves as it was, whatever else of `repos.yml` it changes, nor for one whose list it takes out or empties: that ruleset stays as it is.

#### Scenario: Another attribute changes
- **WHEN** the push changes another attribute of an entry, or the order of the entries
- **THEN** `own-checks` runs for none of them
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c3_a_change_of_another_attribute_applies_no_list

#### Scenario: A list is taken out
- **WHEN** the push takes a `required-checks` out, or the whole entry
- **THEN** `own-checks` does not run for that repository
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c3_a_list_taken_out_or_emptied_applies_nothing
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c3_a_repository_taken_out_or_added_without_a_list_applies_nothing

### Requirement: An adoption applies its own list
For a repository the same run adopts (one the push adds, or one listed and not adopted yet), the job SHALL NOT run `own-checks` beside the adoption, which writes its list already.

#### Scenario: A new repository comes with its list
- **WHEN** the push adds a repository with its `required-checks`
- **THEN** it is adopted, and `own-checks` does not run a second time for it
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c4_a_new_repository_with_its_list_is_adopted_and_no_more

#### Scenario: A repository not adopted yet
- **GIVEN** a repository both commits list and the organisation says is not adopted
- **WHEN** the push changes its `required-checks`
- **THEN** it is adopted, and `own-checks` does not run a second time for it
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c4_a_pending_repository_whose_list_changed_is_adopted_and_no_more

### Requirement: It needs nothing an adoption does not have
The workflow SHALL apply a list with the App token its `adopt` job mints for an adoption, and SHALL ask for no other permission, secret or trigger.

#### Scenario: The workflow's access is read
- **WHEN** `org-adopt.yml` is read as YAML
- **THEN** its triggers, its jobs' permissions, its tokens' permissions and its secrets are those it had before it applied lists
- **TEST** tests/workflows/test_org_adopt_own_checks.py::test_c5_no_permission_secret_or_trigger_was_added
