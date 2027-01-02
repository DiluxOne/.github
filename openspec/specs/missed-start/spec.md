# missed-start

## Purpose

How the hourly sweep (`.github/workflows/autopilot-sweep.yml`, the step "Start a missed one") starts an accepted issue that had its turn on the engine's core and whose run was refused for capacity, where today's passes decide.

## Requirements

### Requirement: A turn on the core that found no place starts once one is free
The sweep SHALL read `core_started` beside `capacity_wait` on an accepted issue's board as the start's own wait for a place, and SHALL start the issue once a place is free, leaving `core_started` on its board. It SHALL hold the issue for `core_started` alone, for the key of any other pass of the sweep, for a lost start already said and for a run of it queued or in progress.

#### Scenario: A place is free
- **GIVEN** an accepted issue whose board has `core_started` and `capacity_wait`
- **WHEN** the sweep runs and a place is free
- **THEN** it asks for the issue's start once, takes `capacity_wait` off and leaves `core_started`
- **TEST** tests/repro/test_issue_2014.py::test_the_sweep_starts_an_issue_that_had_its_turn_and_found_no_place
- **TEST** tests/workflows/test_autopilot_sweep_start.py::test_a_core_turn_refused_for_capacity_is_started_once

#### Scenario: No place is free
- **GIVEN** the same board
- **WHEN** the runs in use still fill a cap
- **THEN** the issue goes on waiting
- **TEST** tests/workflows/test_autopilot_capacity.py::test_a_core_turn_that_found_no_place_starts_once_one_is_free

#### Scenario: Something else holds it
- **GIVEN** `core_started` with no `capacity_wait`, or both with another pass's key, a lost start already said or a run of the issue in progress
- **WHEN** the sweep runs
- **THEN** it starts nothing
- **TEST** tests/workflows/test_autopilot_sweep_start.py::test_a_core_turn_refused_for_capacity_keeps_the_other_holds
- **TEST** tests/workflows/test_autopilot_capacity.py::test_a_core_turn_that_found_no_place_starts_once_one_is_free
