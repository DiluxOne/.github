include dx.mk

# #1367: the family reader's copy (scripts/families/) is the one pinned.
.PHONY: families-verify
families-verify:
	python3 scripts/families.py verify

pre-pr: families-verify

# #1880: the fact checker's copy (scripts/spec-facts/) is the one pinned.
.PHONY: spec-facts-verify
spec-facts-verify:
	python3 scripts/spec-facts.py verify

pre-pr: spec-facts-verify
