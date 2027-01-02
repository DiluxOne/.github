# who-decides

## Purpose

How the engine reads from GitHub whether a person may steer it: `scripts/deciders.py`, which every script and workflow asks before it takes someone's answer, label or correction.

## Requirements

### Requirement: An answer with no role is read once and one that says nothing is read again
When GitHub answers a person's permission with HTTP 200, `permission` `none` and an empty `role_name`, the engine SHALL take it for a complete answer, the role `none`, after one read. When a 200 has neither `role_name` nor `permission`, it SHALL read it again, 3 times in all, and then SHALL say that who decides could not be read, never that the person has no access.

#### Scenario: GitHub says that the login has no role
- **GIVEN** a login GitHub answers for with `permission` `none` and an empty `role_name`, as the App's own
- **WHEN** the list of who may answer is read
- **THEN** that login is read once, with no warning, and is not in the list
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c3_the_bot_without_a_role_leaves_the_maintainer_in_the_list

#### Scenario: A 200 says neither the role nor the permission
- **WHEN** each read of a person's role is a 200 with no `role_name` and no `permission`
- **THEN** it is read 3 times and ends as could not be read, exit 2
- **AND** when a later try gives the role, that role decides
- **TEST** tests/workflows/test_role_read_tries_1977.py::test_2021_a_200_with_neither_role_name_nor_permission_is_read_again

### Requirement: A login that cannot be read does not drop the others from the list
`deciders.py list` SHALL print each login that may, and SHALL end with success, also when the role of another one could not be read on any try: it SHALL warn on stderr with the name of that one and never print it. It SHALL end as could not be read, exit 2, when a login was not read and nobody was printed, and at the third login it cannot read.

#### Scenario: One of three logins cannot be read
- **GIVEN** three logins, two of whom may answer, and one whose role GitHub gives on no try
- **WHEN** the list of who may answer is read
- **THEN** it prints the two, warns with the name of the third, does not print it, and ends with success
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c4_a_login_it_cannot_read_is_warned_about_and_left_out

#### Scenario: Nobody is printed and a login was not read
- **WHEN** no login that was read may, and one could not be read
- **THEN** the list ends with exit 2, never as an empty list
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c4_a_list_with_nobody_in_it_is_no_answer_when_a_login_was_not_read

#### Scenario: GitHub does not answer for several logins
- **WHEN** a third login of the list cannot be read
- **THEN** the list ends there with exit 2, and the logins after it are not read
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c4_the_third_login_it_cannot_read_ends_the_list

#### Scenario: A fix round reads a maintainer's answer
- **GIVEN** a pull request with a stop of the bot and a later answer of a maintainer who may answer
- **WHEN** a fix round is prepared, and GitHub gives no role for the bot's login, or does not answer for another login of the conversation
- **THEN** the round's prompt carries the maintainer's answer, and nothing of who may not answer
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c6_the_fix_round_s_prompt_carries_the_maintainer_s_answer

### Requirement: A caller that reads absence from the list gets the whole list or none
With `--whole`, `deciders.py list` SHALL end with exit 2 at the first login whose role could not be read. Whatever concludes something from a login that is not in the list SHALL ask for it, so that a login not read is never taken for one that does not decide: the check of the conversation before an issue is ready, the hold of a pull request a person closed, the new seal of an edited Spec, and the comments on the family proposal.

#### Scenario: The whole list is asked for and a login cannot be read
- **WHEN** `deciders.py list answer --whole` meets a login whose role GitHub gives on no try
- **THEN** it ends there with exit 2 and names that login
- **TEST** tests/workflows/test_role_read_tries_1977.py::test_c7_a_list_with_a_login_it_cannot_read_exits_2_without_it

#### Scenario: A script concludes from a login that is not in the list
- **WHEN** one of the logins cannot be read while the closed pull request's hold, the Spec's new seal or the family proposal's comments are decided
- **THEN** each takes it for could not be read, and for nobody's decision
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c4_a_caller_that_reads_absence_asks_for_the_whole_list

#### Scenario: An issue's conversation has a login that cannot be read
- **WHEN** the check of an accepted issue cannot read the role of someone who commented
- **THEN** the job fails, and neither the label nor the issue changes
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c4_the_ready_check_never_takes_a_login_it_cannot_read_for_a_stranger

### Requirement: A spent rate limit ends the list with the time of its reset
When GitHub's API rate limit is spent while the list is read, `deciders.py list` SHALL end at once with exit 3 and `rate_limited=<reset, epoch seconds>` as its last line, with `--whole` or without it, and never as one login left out.

#### Scenario: The limit is spent at one of the logins
- **WHEN** the read of a login meets the spent rate limit, also after another login could not be read
- **THEN** the list ends with exit 3 and the time of the reset, and no later login is read
- **TEST** tests/workflows/test_deciders_list_unread_2021.py::test_c5_the_rate_limit_ends_the_list_with_the_time_of_the_reset
