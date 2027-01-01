# dependabot-update-type Specification

## Purpose
Say how the merge decision on Dependabot's pull request of a product knows whether it is a major, a minor or a patch when Dependabot's signed commit names no update type, so that only what cannot be told, and a major, waits for a person.

## Requirements
### Requirement: An npm dependency only the lock names is typed from the lock at the base
When Dependabot's signed commit names no update type for an npm dependency only the lock names (`dependency-type: indirect`), and only npm's lock and manifest files change, the decision SHALL tell its type from the version the commit names and the one version of it installed in the changed `package-lock.json` files at the pull request's base commit, never at its head. Two different installed versions, and what cannot be compared, SHALL be left to a person as a type that could not be read.

#### Scenario: The installed copy is of the same major
- **WHEN** the lock at the base holds 11.0.12 and the commit names 11.0.31
- **THEN** the type is a patch, and the pull request merges on its evidence with no person's step
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_step_reads_each_lock_at_the_base
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_type_is_told_from_the_installed_version

#### Scenario: The installed copy is of another major
- **WHEN** the lock at the base holds 10.2.0 and the commit names 11.0.31
- **THEN** the type is a major, and a person merges it
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_step_reads_each_lock_at_the_base
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_type_is_told_from_the_installed_version

#### Scenario: Two different versions are installed
- **WHEN** the changed locks at the base hold copies of the dependency at two different versions, whatever their majors
- **THEN** the type could not be read, the reason names the dependency, and a person merges it
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_two_different_installed_versions_are_unknown
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_the_step_reads_each_lock_at_the_base

#### Scenario: Another file changes too
- **WHEN** the pull request changes any file that is not a `package-lock.json` or a `package.json`
- **THEN** the lock is not read, and the type could not be read
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_only_an_indirect_npm_bump_with_no_type_reads_the_lock

#### Scenario: The lock does not say it
- **WHEN** a lock cannot be read or has no `packages`, no lock holds the dependency, a version is not `X.Y.Z`, or the installed version is not below the new one
- **THEN** the type could not be read, the reason names the dependency, and a person merges it
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_a_lock_that_does_not_say_it_is_unknown
- **TEST** tests/workflows/test_dependabot_evidence_1467.py::test_1963_a_lock_that_cannot_be_read_or_parsed_is_unknown
