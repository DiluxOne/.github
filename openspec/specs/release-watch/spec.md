# release-watch

## Purpose

What the release watch (`scripts/release-lane.py watch`) does, in the 30 minutes after a release moves `v7`, with a run of an adopted repository that failed in "Set up job" of an engine job: the same step fails when the release names an action that cannot be resolved and when the network cuts the download of a good one, and only the job's log tells the two apart.

## Requirements

### Requirement: A network cut of an action's download does not move v7 back
When every engine job that failed in a run failed in "Set up job" and in no other step, the watch SHALL read each one's log before it moves `v7` back, and SHALL pass the run over when each log shows a network cut and nothing else. It names the run once in its own log, prints nothing of the job's, and then looks at the next run.

#### Scenario: The network cut the download of an action
- **GIVEN** a release that moved `v7`, and a run whose engine job failed in "Set up job"
- **WHEN** the job's log says only that the archive of an action could not be downloaded because the resource was temporarily unavailable
- **THEN** `v7` stays at the release
- **TEST** tests/repro/test_issue_2136.py::test_a_network_cut_while_downloading_an_action_does_not_move_v7_back

#### Scenario: The same run is seen at the next polls
- **WHEN** a run passed over is listed again at each later poll
- **THEN** its job's log is not read again, and the run is named once
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_a_cut_run_is_passed_over_named_and_read_once

#### Scenario: A later run fails on the release
- **WHEN** the run after one passed over failed because an action was not found
- **THEN** `v7` moves back on that later run
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_the_run_after_a_cut_one_still_moves_v7_back

### Requirement: A log shows a network cut only when the runner puts the failure down to the network
The watch SHALL take a log for a network cut only when every line where the runner says why is a network failure (a connection cut, refused or timed out, a host that did not resolve, or a 5xx of GitHub's), there is at least one, and at least one of the runner's lines is an error, not only the warning of a try that was made again.

#### Scenario: Every line that says why is a network failure
- **WHEN** the log holds the warning of a download the network cut, and the error that it failed after its last try
- **THEN** the log is a network cut
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_a_network_failure_of_a_download_is_a_cut

#### Scenario: Another error stands beside the cut
- **WHEN** the log also says that an action could not be found
- **THEN** the log is not a network cut
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_a_cut_beside_another_error_is_not_a_cut

### Requirement: A failed set-up the watch cannot put down to the network moves v7 back
The watch SHALL move `v7` back to the previous release on a run with an engine job failed in "Set up job" when a log holds any other error of the runner's (an action that cannot be resolved, a 4xx, an error it does not know), when a log is empty, cannot be read or holds no error of the runner's, or when another of the engine's own steps failed in the run too.

#### Scenario: The action cannot be resolved, or the log cannot be read
- **WHEN** the log says that an action could not be found, or reading it fails
- **THEN** `v7` moves back
- **TEST** tests/repro/test_issue_2136.py::test_an_action_that_cannot_be_resolved_or_an_unreadable_log_still_moves_v7_back
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_a_log_that_cannot_be_read_or_is_empty_moves_v7_back

#### Scenario: The log holds only the warning of a download tried again
- **WHEN** the log says that a download failed on the network and was tried again, and holds no error
- **THEN** `v7` moves back
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_any_other_log_is_not_a_cut

#### Scenario: A network cut beside another failure
- **WHEN** one engine job's log is a network cut and another's is not, or another engine step failed in the run
- **THEN** `v7` moves back
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_every_engine_job_of_the_run_must_be_a_cut
- **TEST** tests/workflows/test_release_watch_network_cut.py::test_another_failed_engine_step_moves_v7_back_with_no_log_read
