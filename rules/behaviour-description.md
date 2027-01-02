---
id: behaviour-description
level: mandatory
applies_to: {all: true}
enforced_by: [review, {check: conventions}]
---
# A behaviour and its description change together

A repository says how it behaves today in `openspec/specs/<capability>/spec.md`, as [OpenSpec](https://github.com/Fission-AI/OpenSpec) does. A change that alters what the product does changes, in the same pull request, the requirement that describes it: added for a new behaviour, reworded for one that changes, removed with one that goes. What the description says is what the code does at that commit, never what is planned.

A requirement is a heading `### Requirement: <name>` with what the product SHALL do; each of its scenarios is a heading `#### Scenario: <name>`, and names every test that proves it on a line of its own, `- **TEST** <file>::<name>`:

```markdown
### Requirement: It greets a person by name
The app SHALL greet with the name it is given.

#### Scenario: A name is given
- **WHEN** the app is given a name
- **THEN** it greets with it
- **TEST** tests/test_app.py::test_greets_by_name
```

`<file>` is a path from the repository's root, there at the commit; `<name>` is the test's name as that file has it (its own, without its class), and runs to the end of the line. A requirement's name says what the product does and lasts: no issue number (`#12`) and no criterion id (`C1`) in it, which say nothing once the issue is closed. A requirement a change adds or rewrites has at least one scenario, every scenario at least one such line, and the change touches at least one of those tests: a new behaviour comes with the test that proves it, a changed one with its test changed.

A change that alters no behaviour (a refactor, a rename nobody sees) says so in its description, on a line of its own under What changes: `Behaviour: none, <reason>`. When the test of a described behaviour changed and the behaviour did not, the line quotes the requirement it answers for: `Behaviour: none, "<requirement>" <reason>`. Two more lines say what became of a requirement: `Behaviour: corrected "<requirement>", <what the code does>` when the description was wrong and not the code (it answers for a requirement whose tests the change does not touch), and `Behaviour: removed "<requirement or scenario>", <why>` when one goes: a requirement or a scenario never goes without that line, and the one of a requirement answers for its scenarios. One that is renamed goes under its old name; one that only moves, to another description or requirement, does not go.

What counts as a change of behaviour: every file but the ones [`policy/behaviour.yml`](../policy/behaviour.yml) lists as `none` (tests, documentation, images, licences, lock files, translations, issue forms). The instructions an agent follows (AGENTS.md, a rule, a skill, a review profile) are behaviour, never documentation, whatever their format: they are its `instructions`, with those of the repository's kind (`instructions:` in `kinds/<kind>/pack.yml`).

How it is held: the conventions check, and the local review before it, run [`scripts/openspec.py`](../scripts/openspec.py) `check`, which reads git and nothing else, and, when `openspec/` changed, OpenSpec's own validator on it with `--strict` (`validate`, pinned in `scripts/openspec/`). `check` names the requirement a change left as it was: the one whose own test changed, else the ones that name a changed file. Of each requirement the change adds or rewrites, it refuses a name with an issue's number or a criterion's id, a scenario with no test, a test that is not there and one the change left alone. It names a requirement or a scenario that went with no `removed` line, whatever files changed, so a merge that drops what `main` described is never silent. Org.yml `behaviour-description` says what an error does: `required` fails the check, and `warn`, the test repository's, shows it. The autopilot is held to it before that: its Spec starts from the requirements the change touches and corrects the ones the code proves false, never the code from them, and its pull request is not marked ready while the check fails, nor while a requirement a `corrected` line names is as it was. When the autopilot brings a branch in step with `main`, it merges a description in conflict by requirement and scenario, not by line; what both sides changed differently keeps what `main` has, and the branch's own change is worked into it. The review reads what no script can: whether the requirement says what the code does, and whether the reason of a `none` is true.

Why: with the requests in closed issues alone, nobody can tell what the product does today without reading them all, and the next change is specified from a guess. A description nothing holds to the code goes false with the first change that forgets it.
