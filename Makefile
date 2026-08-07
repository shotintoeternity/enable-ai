.POSIX:
.PHONY: help venv test lint detect matrix benchmark-plan target-benchmark-table content-demo aws-benchmark-instances clean

PYTHON ?= python3
VENV   ?= .venv
BIN     = $(VENV)/bin

help:
	@echo "make test    - run the test suite"
	@echo "make lint    - byte-compile everything, catching syntax errors"
	@echo "make detect  - probe this machine and report the backend it would use"
	@echo "make matrix  - run the selector against every fixture, for the record"
	@echo "make benchmark-plan - print the benchmark cases without contacting a model"
	@echo "make target-benchmark-table - print the WP2 target benchmark table"
	@echo "make content-demo - build and query the demo content-pack index"
	@echo "make aws-benchmark-instances - list disposable AWS benchmark VMs"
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

benchmark-plan: venv
	$(BIN)/python scripts/benchmark_endpoint.py --from tests/fixtures/dev_mac_metal.json \
		--model qwen3-8b-q4_k_m --plan-only

target-benchmark-table: venv
	$(BIN)/python scripts/target_benchmark_table.py

content-demo: venv
	PYTHONPATH=tools $(BIN)/python -m enable_ai_content.cli index examples/content-packs/demo-public-domain \
		--output examples/content-packs/demo-public-domain/index.json \
		--built-at 2026-08-07T00:00:00+00:00
	PYTHONPATH=tools $(BIN)/python -m enable_ai_content.cli search examples/content-packs/demo-public-domain/index.json \
		"fever headache rash"
	PYTHONPATH=tools $(BIN)/python -m enable_ai_content.cli answer examples/content-packs/demo-public-domain/index.json \
		"what should I ask a fever patient?" --model qwen3-4b-quick --limit 1

aws-benchmark-instances:
	scripts/aws_cpu_benchmark_instance.sh list

clean:
	rm -rf $(VENV) .pytest_cache
	find . -name __pycache__ -type d -exec rm -rf {} +
