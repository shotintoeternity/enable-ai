.POSIX:
.PHONY: help venv test lint detect matrix clean

PYTHON ?= python3
VENV   ?= .venv
BIN     = $(VENV)/bin

help:
	@echo "make test    - run the test suite"
	@echo "make lint    - byte-compile everything, catching syntax errors"
	@echo "make detect  - probe this machine and report the backend it would use"
	@echo "make matrix  - run the selector against every fixture, for the record"
	@echo "make clean   - remove the venv and caches"

$(BIN)/pytest:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --quiet --upgrade pip
	$(BIN)/pip install --quiet -e '.[dev]'

venv: $(BIN)/pytest

test: venv
	$(BIN)/pytest

lint: venv
	$(BIN)/python -m compileall -q tools tests scripts

detect: venv
	$(BIN)/enable-ai-detect

# Prints what every machine in the supported matrix would select. This is the artifact to
# paste into a report or an issue — it is the whole decision table on one screen.
matrix: venv
	@for f in tests/fixtures/*.json; do \
		echo "=== $$f ==="; \
		$(BIN)/enable-ai-detect --from "$$f"; \
		echo; \
	done

clean:
	rm -rf $(VENV) .pytest_cache
	find . -name __pycache__ -type d -exec rm -rf {} +
