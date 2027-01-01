# self-tests

## Purpose

How the pytest files under `tests/` of this repository run on a pull request and in the merge queue: the four pytest jobs of `.github/workflows/pull-request.yml`, which the required check "Scripts (self-tests)" gathers.

## Requirements

### Requirement: A shard of the tests runs over the runner's processors
Each pytest job SHALL run the files of its shard in one process per processor of its runner, with a version of pytest-xdist written exactly. It SHALL run the same tests as one process would, and keep each file whole in one process, its tests in the file's order.

#### Scenario: A job runs its shard
- **WHEN** one of the four pytest jobs runs
- **THEN** it installs pytest-xdist at an exact version, the same in the four, and runs pytest over the processors, dealing whole files
- **TEST** tests/workflows/test_self_test_processors.py::test_c1_each_job_runs_its_shard_over_the_processors

#### Scenario: The tests of a shard are spread
- **WHEN** a shard runs over more than one processor
- **THEN** it runs and passes as many tests as in one process, the same ones
- **TEST** tests/workflows/test_self_test_processors.py::test_c2_a_shard_runs_the_same_tests_as_in_one_process

#### Scenario: A file has several tests
- **WHEN** a shard runs a file with several tests
- **THEN** they all run in one process, in the order the file has them
- **TEST** tests/workflows/test_self_test_processors.py::test_c3_a_file_runs_whole_in_one_process_in_its_order

### Requirement: A failing test is named whatever process it ran in
A pytest job SHALL end red when a test fails in any of its processes, and its log SHALL have a `FAILED` line that names each failing test.

#### Scenario: Tests fail in one process or in several
- **WHEN** a test fails in one of the processes, or one fails in each
- **THEN** the job's step fails, its log names each failing test, and the other tests still run
- **TEST** tests/workflows/test_self_test_processors.py::test_c4_a_failing_test_in_any_process_is_red_and_named
