# dependabot-update-type Specification

## Purpose
Say how the merge decision on Dependabot's pull request of a product knows whether it is a major, a minor or a patch when Dependabot's signed commit names no update type, so that only what cannot be told, and a major, waits for a person.

## Requirements
### Requirement: An npm dependency only the lock names is typed from the lock at the base
When Dependabot's signed commit names no update type for an npm dependency only the lock names (`dependency-type: indirect`), and only npm's lock and manifest files change, the decision SHALL tell its type from the version the commit names and every copy of it installed in each changed `package-lock.json` at the pull request's base commit, never at its head. The highest type among the copies SHALL decide. What cannot be compared SHALL be left to a person.

#### Scenario: The installed copy is of the same major
- **WHEN** the lock at the base holds 11.0.12 and the commit names 11.0.31
- **THEN** the type is a patch, and the pull request merges on its evidence with no person's step
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_step_reads_each_lock_at_the_base
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_type_is_told_from_the_installed_version

#### Scenario: A copy of another major is installed
- **WHEN** one of the copies the lock at the base holds is of another major than the version the commit names
- **THEN** the type is a major, and a person merges it
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_highest_type_of_every_installed_copy_decides

#### Scenario: Another file changes too
- **WHEN** the pull request changes any file that is not a `package-lock.json` or a `package.json`
- **THEN** the lock is not read, and the type could not be read
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_only_an_indirect_npm_bump_with_no_type_reads_the_lock

#### Scenario: The lock does not say it
- **WHEN** a lock cannot be read or has no `packages`, no lock holds the dependency, a version is not `X.Y.Z`, or no installed copy is below the new version
- **THEN** the type could not be read, the reason names the dependency, and a person merges it
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_a_lock_that_does_not_say_it_is_unknown
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_a_lock_that_cannot_be_read_or_parsed_is_unknown
