# Checks that need no OpenSearch.

.PHONY: check

check:
	python3 scripts/validate_dashboards.py
	python3 tests/test_validate_dashboards.py
