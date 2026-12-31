# issue-dependencies

## Purpose

What an accepted issue waits for before the autopilot starts on it: the issues that block it (GitHub's "blocked by"), as `scripts/depends.py` reads and judges them.

## Requirements

### Requirement: A dropped part of a completed blocker counts for nothing
When a blocker closed as completed is judged through its parts, a part closed as not planned SHALL neither hold the issue it blocks nor ask anybody: the blocker's other parts decide, and with none left the blocker is done. A part that is open, that could not be read or that was closed for another reason, such as a duplicate, is not a dropped one and SHALL be judged as before.

#### Scenario: One part was dropped and the others are done
- **WHEN** a blocker closed as completed has a part closed as not planned and its other parts are done
- **THEN** the blocker is done, nobody is asked, and the issue it blocked starts
- **TEST** tests/workflows/test_depends_parent.py::test_a_dropped_part_counts_for_nothing

#### Scenario: Every part was dropped
- **WHEN** all the parts of a blocker closed as completed were closed as not planned
- **THEN** the blocker is done and the issue it blocked starts
- **TEST** tests/workflows/test_depends_parent.py::test_a_parent_whose_parts_were_all_dropped_starts_what_it_blocked

#### Scenario: Another part is still open
- **WHEN** a blocker closed as completed has a dropped part and one that is still open
- **THEN** the issue it blocks waits for the open one
- **TEST** tests/workflows/test_depends_parent.py::test_a_part_still_open_beside_a_dropped_one_holds_it

#### Scenario: A part was closed as a duplicate
- **WHEN** a part of a blocker closed as completed was closed as a duplicate
- **THEN** the issue it blocks waits, and whoever decides there is asked
- **TEST** tests/workflows/test_depends_parent.py::test_a_part_closed_as_a_duplicate_still_asks
