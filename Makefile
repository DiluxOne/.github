include dx.mk

# #1367: the family reader's copy (scripts/families/) is the one pinned.
.PHONY: families-verify
families-verify:
	python3 scripts/families.py verify

pre-pr: families-verify
