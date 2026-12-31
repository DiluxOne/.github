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

# #1984: GitHub is read in scripts/facts.py: no new read of it elsewhere, and
# no new board key that remembers something was tried.
.PHONY: facts-boundary
facts-boundary:
	python3 scripts/facts-boundary.py check

pre-pr: facts-boundary
