# Developer commands. `make check` runs everything CI runs.
PYTHON ?= python3
RUFF_VERSION := 0.17.8
RUFF ?= $(shell command -v uvx >/dev/null 2>&1 && echo "uvx ruff@$(RUFF_VERSION)" || echo ruff)
TESTS := $(wildcard tests/test_*.py)

.PHONY: help lint format format-check test build build-check check $(TESTS)

help: ## list the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 16

lint: ## report code problems
	$(RUFF) check .

format: ## fix formatting and import order
	$(RUFF) check --select I --fix .
	$(RUFF) format .

format-check: ## report files that `make format` would change
	$(RUFF) format --check .

test: ## run the unit tests, one process per file
	@$(MAKE) --no-print-directory -j4 $(TESTS)

$(TESTS):
	@$(PYTHON) -m unittest $@

build: ## regenerate plugin-everyday/ from plugin/ and variants/
	$(PYTHON) scripts/build_variants.py

build-check: ## fail if plugin-everyday/ is out of date
	$(PYTHON) scripts/build_variants.py --check

check: lint format-check build-check test ## everything CI runs
