.POSIX:
.PHONY: gutenberg-mirror-list help venv test lint detect matrix benchmark-plan target-benchmark-capture-plan target-benchmark-capture-status benchmark-capture-validate target-benchmark-table target-benchmark-doc content-demo request-admission-demo lora-text-demo data-sync-demo mesh-hardware-capture-plan mesh-hardware-capture-validate client-shell-demo gutenberg-pack gutenberg-catalogue gutenberg-fetch gutenberg-bulk-pack gutenberg-refusal-census content-search-benchmark content-index-upgrade web-ui-serve web-ui-render web-external-origin-check reader-path-measure reader-path-check os-image-plan os-image-build os-image-boot-test os-image-candidate-boot-test update-bundle-build update-bundle-validate usb-update-image-apply slot-rollback-simulate firstboot-health-proof reproducibility-proof-capture-plan reproducibility-proof-validate tts-benchmark aws-benchmark-instances clean

PYTHON ?= python3
VENV   ?= .venv
BIN     = $(VENV)/bin

help:
	@echo "make test    - run the test suite"
	@echo "make lint    - byte-compile everything, catching syntax errors"
	@echo "make detect  - probe this machine and report the backend it would use"
	@echo "make matrix  - run the selector against every fixture, for the record"
	@echo "make benchmark-plan - print the benchmark cases without contacting a model"
	@echo "make target-benchmark-capture-plan TARGET=p40 MODEL_FILE=/path/model.gguf - print target capture commands"
	@echo "make target-benchmark-capture-status - report which WP2 target captures remain open"
	@echo "make benchmark-capture-validate PROBE=/path BENCHMARK=/path - validate WP2 measured rows"
	@echo "make target-benchmark-table - print the WP2 target benchmark table"
	@echo "make target-benchmark-doc - rewrite docs/TARGET_BENCHMARKS.md"
	@echo "make content-demo - build and query the demo content-pack index"
	@echo "make request-admission-demo - show Quick / Think / Deep Think admission decisions"
	@echo "make lora-text-demo - queue, hand off and receive one LoRa text message locally"
	@echo "make data-sync-demo - run an interrupted local data-tier bundle exchange"
	@echo "make mesh-hardware-capture-plan SCENARIO=lora-text|data-sync - print WP4 field capture commands"
	@echo "make mesh-hardware-capture-validate PLAN=/path/plan.json - validate WP4 field evidence"
	@echo "make client-shell-demo - queue one offline-first client request locally"
	@echo "make content-search-benchmark INDEX=/path/to/index.sqlite3 - time a reader's question on a real index"
	@echo "make content-index-upgrade INDEX=/path/to/index.sqlite3 - add term statistics to a version-2 index"
	@echo "make gutenberg-pack [OUTPUT=/path] [CACHE=/path] - build the WP3 Project Gutenberg content pack"
	@echo "make gutenberg-catalogue [CATALOGUE_OUT=/path] - build the searchable directory of every Gutenberg work"
	@echo "make gutenberg-fetch MIRROR=/path [LIMIT=1000] [JOBS=4] - fetch texts from a Gutenberg mirror in parallel"
	@echo "make gutenberg-bulk-pack MIRROR=/path [LIMIT=1000] - build a pack from a local Gutenberg rsync mirror"
	@echo "make gutenberg-refusal-census MIRROR=/path MACHINE=name - count what the pack guards refuse, and why"
	@echo "make search-page-measure LIBRARY=/path - time the reader's own search over a real index"
	@echo "make web-ui-serve [PORT=8080] [LIBRARY=/path] - serve the WP5 reader interface on this machine"
	@echo "make web-ui-render [PAGE=/library] - print one interface page without opening a socket"
	@echo "make web-external-origin-check - fail if anything the hub serves reaches for the internet"
	@echo "make reader-path-measure [OUTPUT=/path] - count what a reader must read, in every language the hub offers"
	@echo "make reader-path-check - fail a page that has grown past what a reader was measured to get through"
	@echo "make os-image-plan VERSION=2026.08.09 ARCH=arm64 - print the WP1 image build plan"
	@echo "make os-image-build VERSION=2026.08.09 ARCH=arm64 ROOT_PASSWORD_HASH_FILE=/path UPDATE_PUBLIC_KEY_FILE=/path - build the WP1 image on Linux"
	@echo "make os-image-boot-test [IMAGE=/path] [MODE=as-built|grub-modules|both] [ROOT_PASSWORD_FILE=/path] - boot the WP1 image under qemu"
	@echo "make os-image-candidate-boot-test ROOT_PASSWORD_FILE=/path [USB_IMAGE=/path] [SCENARIO=usb-update|candidate-promoted|candidate-health-failure|candidate-exhausted] - boot the WP1 A/B candidate rows"
	@echo "make update-bundle-build FROM_IMAGE=/path PRIVATE_KEY=/path OUTPUT_DIR=/path - build and sign a WP1 update bundle"
	@echo "make update-bundle-validate BUNDLE=/path - validate a WP1 OS update bundle"
	@echo "make usb-update-image-apply IMAGE=/path BUNDLE=/path ARCH=arm64 LOG=/path - apply a WP1 bundle to a local image"
	@echo "make slot-rollback-simulate SCENARIO=health-failure - simulate the WP1 A/B slot state machine"
	@echo "make firstboot-health-proof [SCENARIO=health-failure] - run the WP1 first-boot health check against a staged hub"
	@echo "make reproducibility-proof-capture-plan - print the WP6 second-machine proof runbook"
	@echo "make reproducibility-proof-validate PROOF=/path ROOT=/path - validate a WP6 proof packet"
	@echo "make tts-benchmark - run Piper ONNX TTS benchmark if artifacts are present"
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
	$(BIN)/villagewell-detect

# Prints what every machine in the supported matrix would select. This is the artifact to
# paste into a report or an issue — it is the whole decision table on one screen.
matrix: venv
	@for f in tests/fixtures/*.json; do \
		echo "=== $$f ==="; \
		$(BIN)/villagewell-detect --from "$$f"; \
		echo; \
	done

benchmark-plan: venv
	$(BIN)/python scripts/benchmark_endpoint.py --from tests/fixtures/dev_mac_metal.json \
		--model qwen3-8b-q4_k_m --plan-only

target-benchmark-capture-plan: venv
	@test -n "$(TARGET)" || (echo "TARGET=p40, mi50, rk3588 or pi5 is required" >&2; exit 2)
	@test -n "$(MODEL_FILE)" || (echo "MODEL_FILE=/path/to/model.gguf is required" >&2; exit 2)
	$(BIN)/python scripts/target_benchmark_capture_plan.py "$(TARGET)" --model-file "$(MODEL_FILE)"

target-benchmark-capture-status: venv
	$(BIN)/python scripts/target_benchmark_capture_status.py

benchmark-capture-validate: venv
	@test -n "$(PROBE)" || (echo "PROBE=/path/to/captured-probe.json is required" >&2; exit 2)
	@test -n "$(BENCHMARK)" || (echo "BENCHMARK=/path/to/benchmark.jsonl is required" >&2; exit 2)
	$(BIN)/python scripts/validate_benchmark_capture.py --probe "$(PROBE)" --benchmark "$(BENCHMARK)"

target-benchmark-table: venv
	$(BIN)/python scripts/target_benchmark_table.py

target-benchmark-doc: venv
	$(BIN)/python scripts/target_benchmark_table.py --write docs/TARGET_BENCHMARKS.md

content-demo: venv
	PYTHONPATH=tools $(BIN)/python -m villagewell_content.cli index examples/content-packs/demo-public-domain \
		--output examples/content-packs/demo-public-domain/index.sqlite3 \
		--built-at 2026-08-07T00:00:00+00:00
	PYTHONPATH=tools $(BIN)/python -m villagewell_content.cli search examples/content-packs/demo-public-domain/index.sqlite3 \
		"fever headache rash"
	PYTHONPATH=tools $(BIN)/python -m villagewell_content.cli answer examples/content-packs/demo-public-domain/index.sqlite3 \
		"what should I ask a fever patient?" --model qwen3-4b-quick --limit 1

request-admission-demo: venv
	PYTHONPATH=tools $(BIN)/python -m villagewell_runtime.cli admit --from tests/fixtures/hub_b_p40.json \
		--mode quick --available-gib 24
	PYTHONPATH=tools $(BIN)/python -m villagewell_runtime.cli admit --from tests/fixtures/hub_b_p40.json \
		--mode deep-think --available-gib 24 --queued-cost 3
	PYTHONPATH=tools $(BIN)/python -m villagewell_runtime.cli admit --from tests/fixtures/hub_a_pi5.json \
		--mode quick --available-gib 1

lora-text-demo: venv
	rm -rf .demo/lora-text
	mkdir -p .demo/lora-text
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli lora-enqueue \
		--spool .demo/lora-text/hub-a --from hub-a --to client-1 \
		--message-id hub-a-000001 --created-at 2026-08-08T00:00:00Z \
		--body "Bring workbook 2 tomorrow"
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli lora-status \
		--spool .demo/lora-text/hub-a --now 2026-08-08T00:00:30Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli lora-handoff \
		--spool .demo/lora-text/hub-a --radio-out .demo/lora-text/radio.jsonl \
		--radio-id jsonl-radio --now 2026-08-08T00:01:00Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli lora-receive \
		--spool .demo/lora-text/client-1 --radio-in .demo/lora-text/radio.jsonl \
		--received-at 2026-08-08T00:02:00Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli lora-status \
		--spool .demo/lora-text/client-1 --now 2026-08-08T00:02:30Z

data-sync-demo: venv
	rm -rf .demo/data-sync
	mkdir -p .demo/data-sync/source
	printf "Village Well local sync demo payload split into several small blocks.\n" > .demo/data-sync/source/demo.txt
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli data-bundle-create \
		--spool .demo/data-sync/hub-a \
		--source .demo/data-sync/source/demo.txt \
		--bundle-id content-pack-demo-2026.08.09 \
		--kind content-pack \
		--version 2026.08.09 \
		--block-size 16 \
		--created-at 2026-08-09T00:00:00Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli data-pull \
		--spool .demo/data-sync/hub-b \
		--peer-spool .demo/data-sync/hub-a \
		--bundle-id content-pack-demo-2026.08.09 \
		--max-blocks 1 \
		--now 2026-08-09T00:01:00Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli data-pull \
		--spool .demo/data-sync/hub-b \
		--peer-spool .demo/data-sync/hub-a \
		--bundle-id content-pack-demo-2026.08.09 \
		--now 2026-08-09T00:02:00Z
	PYTHONPATH=tools $(BIN)/python -m villagewell_mesh.cli data-catalog \
		--spool .demo/data-sync/hub-b

mesh-hardware-capture-plan:
	@test -n "$(SCENARIO)" || (echo "SCENARIO=lora-text or SCENARIO=data-sync is required" >&2; exit 2)
	$(PYTHON) scripts/mesh_hardware_capture_plan.py "$(SCENARIO)"

mesh-hardware-capture-validate:
	@test -n "$(PLAN)" || (echo "PLAN=/path/to/mesh-capture-plan.json is required" >&2; exit 2)
	$(PYTHON) scripts/validate_mesh_hardware_capture.py --plan "$(PLAN)"

client-shell-demo: venv
	rm -rf .demo/client-shell
	mkdir -p .demo/client-shell
	PYTHONPATH=tools $(BIN)/python -m villagewell_client.cli ask \
		--spool .demo/client-shell \
		--request-id req-001 \
		--created-at 2026-08-09T00:00:00Z \
		--prompt "Translate 'good morning' into Spanish"
	PYTHONPATH=tools $(BIN)/python -m villagewell_client.cli status \
		--spool .demo/client-shell
	PYTHONPATH=tools $(BIN)/python -m villagewell_client.cli show \
		--spool .demo/client-shell req-001

# The first real content pack. CACHE keeps the fetched text so a rebuild asks Gutenberg for
# nothing; the pack itself is build output and is not committed.
PACK_DEFINITION ?= content-packs/gutenberg-starter.json
OUTPUT          ?= dist/content-packs/gutenberg-starter
CACHE           ?= .build/gutenberg-cache

gutenberg-pack: venv
	$(BIN)/python scripts/build_gutenberg_content_pack.py \
		--definition $(PACK_DEFINITION) \
		--output-dir $(OUTPUT) \
		--cache-dir $(CACHE) \
		--record $(OUTPUT)-build-record.json

# Every work Gutenberg has, as a directory the hub can search. One request to the catalogue
# feed, which is the route Gutenberg's robot-access policy points automated users at.
CATALOGUE_OUT ?= dist/content-packs/gutenberg-catalogue.sqlite3

gutenberg-catalogue: venv
	$(BIN)/python scripts/build_gutenberg_catalogue.py \
		--output $(CATALOGUE_OUT) \
		--cache-dir $(CACHE) \
		--record $(CATALOGUE_OUT)-record.json

# A pack of many books, read from a local mirror. Populate the mirror first -- the website is
# for human users, and bulk access to it will get an address blocked:
#
#   rsync -a --files-from=ids.txt aleph.gutenberg.org::gutenberg-epub $(MIRROR)/
#
# where ids.txt holds one `<id>/pg<id>.txt` per line. `make gutenberg-mirror-list` writes one.
LIMIT     ?= 1000
LANGUAGE  ?= en
BULK_OUT  ?= dist/content-packs/gutenberg-$(LANGUAGE)-bulk

gutenberg-mirror-list: venv
	@test -n "$(CATALOGUE_OUT)" || (echo "CATALOGUE_OUT is required" >&2; exit 2)
	@$(BIN)/python -c "import sqlite3,sys; \
c=sqlite3.connect('$(CATALOGUE_OUT)'); \
[sys.stdout.write('%d/pg%d.txt\n' % (r[0], r[0])) for r in \
c.execute(\"SELECT id FROM work WHERE kind='Text' AND language=? ORDER BY id LIMIT ?\", ('$(LANGUAGE)', $(LIMIT)))]"

JOBS ?= 4

gutenberg-fetch: venv
	@test -n "$(MIRROR)" || (echo "MIRROR=/path/to/local/mirror is required" >&2; exit 2)
	$(BIN)/python scripts/fetch_gutenberg_mirror.py \
		--catalogue $(CATALOGUE_OUT) \
		--destination $(MIRROR) \
		--language $(LANGUAGE) \
		--limit $(LIMIT) \
		--jobs $(JOBS)

gutenberg-bulk-pack: venv
	@test -n "$(MIRROR)" || (echo "MIRROR=/path/to/rsync/mirror is required" >&2; exit 2)
	$(BIN)/python scripts/build_gutenberg_content_pack.py \
		--definition content-packs/gutenberg-bulk.json \
		--from-catalogue $(CATALOGUE_OUT) \
		--language $(LANGUAGE) \
		--limit $(LIMIT) \
		--mirror-root $(MIRROR) \
		--output-dir $(BULK_OUT) \
		--record $(BULK_OUT)-record.json

# What the guards refuse across a mirror, and why. This makes the same decision the pack build
# makes and writes no pack, so the refusal rate after a stripping change costs minutes instead
# of a two-hour build and 38 GB of output. MACHINE is asked for because a rate measured over a
# sample of the archive and a rate measured over all of it are different numbers.
REFUSAL_REPORT ?= measurements/wp3-boilerplate-recovery/refusals.json

gutenberg-refusal-census: venv
	@test -n "$(MIRROR)" || (echo "MIRROR=/path/to/rsync/mirror is required" >&2; exit 2)
	$(BIN)/python scripts/measure_gutenberg_refusals.py \
		--mirror-root $(MIRROR) \
		--machine "$(MACHINE)" \
		--json $(REFUSAL_REPORT)

# What a reader's question costs on a real index. INDEX is required and is deliberately not
# defaulted: the number this produces is only worth taking on the pack it names, on a machine
# it names, and the whole-archive index this was built for lives on the build machine rather
# than here. See docs/BUILD_MACHINE.md.
INDEX ?=
SEARCH_MEASUREMENT ?= measurements/wp3-search-at-scale/search-at-scale.json

content-search-benchmark: venv
	@test -n "$(INDEX)" || (echo "INDEX=/path/to/index.sqlite3 is required" >&2; exit 2)
	$(BIN)/python scripts/benchmark_content_search.py $(INDEX) \
		--output $(SEARCH_MEASUREMENT)

# What a second question costs when the hub remembers the first. Needs a real library and a
# real model service: a conversation's cost is prompt processing, and a fixture has none.
FOLLOW_UP_MEASUREMENT ?= measurements/wp5-follow-up/follow-up.json
FOLLOW_UP_QUESTION ?= how do you treat a snake bite
FOLLOW_UP_NEXT ?= what about for a child

follow-up-wait-measure: venv
	@test -n "$(LIBRARY)" || (echo "LIBRARY=/path/to/library is required" >&2; exit 2)
	@test -n "$(MODEL_ENDPOINT)" || (echo "MODEL_ENDPOINT=http://host:port is required" >&2; exit 2)
	$(BIN)/python scripts/measure_follow_up_wait.py \
		--library-root $(LIBRARY) \
		--endpoint $(MODEL_ENDPOINT) \
		--question "$(FOLLOW_UP_QUESTION)" \
		--follow-up "$(FOLLOW_UP_NEXT)" \
		--model-file "$(MODEL_FILE)" \
		--server-command "$(SERVER_COMMAND)" \
		--output $(FOLLOW_UP_MEASUREMENT)

# What a reader waits for when they search the books themselves. Needs a real library with a
# real index; no model, because there is no model in that path.
SEARCH_PAGE_MEASUREMENT ?= measurements/wp5-search-page/search-page.json

search-page-measure: venv
	@test -n "$(LIBRARY)" || (echo "LIBRARY=/path/to/library is required" >&2; exit 2)
	$(BIN)/python scripts/measure_search_page.py \
		--library-root $(LIBRARY) \
		--output $(SEARCH_PAGE_MEASUREMENT)

# Add the term statistics a version-2 index does not carry, without rebuilding it.
content-index-upgrade: venv
	@test -n "$(INDEX)" || (echo "INDEX=/path/to/index.sqlite3 is required" >&2; exit 2)
	$(BIN)/python scripts/backfill_index_term_stats.py $(INDEX)

# The reader-facing interface, served the way a hub serves it. LISTEN defaults to every
# interface on this machine so the page can be opened from a phone on the same network,
# which is the only way to check it on the browser it is actually for.
LIBRARY ?= examples/content-packs
PORT    ?= 8080
LISTEN  ?= 0.0.0.0
HUB_NAME ?= The Village Well
PAGE     ?= /

web-ui-serve: venv
	PYTHONPATH=tools $(BIN)/python -m villagewell_web.cli serve \
		--library-root $(LIBRARY) --hub-name '$(HUB_NAME)' --port $(PORT) --bind $(LISTEN)

web-ui-render: venv
	PYTHONPATH=tools $(BIN)/python -m villagewell_web.cli render \
		--library-root $(LIBRARY) --hub-name '$(HUB_NAME)' $(PAGE)

web-external-origin-check: venv
	$(BIN)/python scripts/validate_no_external_origins.py --library-root $(LIBRARY)

# What a reader has to get through, page by page and language by language. The measurement
# writes the numbers; the check refuses a page that has grown past them.
reader-path-measure: venv
	$(BIN)/python scripts/measure_reader_path.py --library-root $(LIBRARY) $(if $(OUTPUT),--output $(OUTPUT),)

reader-path-check: venv
	$(BIN)/python scripts/validate_reader_path.py --library-root $(LIBRARY)

os-image-plan:
	@test -n "$(VERSION)" || (echo "VERSION=2026.08.09 is required" >&2; exit 2)
	@test -n "$(ARCH)" || (echo "ARCH=arm64 or ARCH=x86_64 is required" >&2; exit 2)
	$(PYTHON) scripts/build_os_image_artifact.py --version "$(VERSION)" --architecture "$(ARCH)" --plan-only

os-image-build:
	@test -n "$(VERSION)" || (echo "VERSION=2026.08.09 is required" >&2; exit 2)
	@test -n "$(ARCH)" || (echo "ARCH=arm64 or ARCH=x86_64 is required" >&2; exit 2)
	@test -n "$(ROOT_PASSWORD_HASH_FILE)" || (echo "ROOT_PASSWORD_HASH_FILE=/path/to/hash is required: see docs/OS_IMAGE.md" >&2; exit 2)
	@test -n "$(UPDATE_PUBLIC_KEY_FILE)" || (echo "UPDATE_PUBLIC_KEY_FILE=/path/to/update-signing.pub is required: see docs/OS_IMAGE.md" >&2; exit 2)
	$(PYTHON) scripts/build_os_image_artifact.py --version "$(VERSION)" --architecture "$(ARCH)" \
		--root-password-hash-file "$(ROOT_PASSWORD_HASH_FILE)" \
		--update-public-key-file "$(UPDATE_PUBLIC_KEY_FILE)"

os-image-boot-test:
	$(PYTHON) scripts/boot_test_os_image.py $(if $(IMAGE),--image "$(IMAGE)") $(if $(MODE),--mode "$(MODE)") \
		$(if $(BUILD_RECORD),--build-record "$(BUILD_RECORD)") \
		$(if $(ROOT_PASSWORD_FILE),--root-password-file "$(ROOT_PASSWORD_FILE)")

os-image-candidate-boot-test:
	@test -n "$(ROOT_PASSWORD_FILE)" || (echo "ROOT_PASSWORD_FILE=/path/to/password is required: every scenario stages its candidate from the hub's console" >&2; exit 2)
	$(PYTHON) scripts/candidate_boot_test.py --root-password-file "$(ROOT_PASSWORD_FILE)" \
		$(if $(IMAGE),--image "$(IMAGE)") $(if $(SCENARIO),--scenario "$(SCENARIO)") \
		$(if $(USB_IMAGE),--usb-image "$(USB_IMAGE)") \
		$(if $(BUILD_RECORD),--build-record "$(BUILD_RECORD)")

update-bundle-build:
	@test -n "$(FROM_IMAGE)" || (echo "FROM_IMAGE=/path/to/hub.img is required" >&2; exit 2)
	@test -n "$(PRIVATE_KEY)" || (echo "PRIVATE_KEY=/path/to/update-signing.key is required" >&2; exit 2)
	@test -n "$(OUTPUT_DIR)" || (echo "OUTPUT_DIR=/path is required" >&2; exit 2)
	$(PYTHON) scripts/build_update_bundle.py --from-image "$(FROM_IMAGE)" \
		--build-record "$(if $(BUILD_RECORD),$(BUILD_RECORD),measurements/wp1-os-image-arm64/build-record.json)" \
		--bundle-id "$(if $(BUNDLE_ID),$(BUNDLE_ID),enable-ai-hub-os-update)" \
		--version "$(if $(VERSION),$(VERSION),2026.08.11)" \
		--architecture "$(if $(ARCH),$(ARCH),arm64)" \
		--private-key "$(PRIVATE_KEY)" $(if $(PUBLIC_KEY),--public-key "$(PUBLIC_KEY)") \
		--output-dir "$(OUTPUT_DIR)" $(if $(USB_IMAGE),--usb-image "$(USB_IMAGE)") \
		$(if $(OUTPUT_RECORD),--output-record "$(OUTPUT_RECORD)")

update-bundle-validate: venv
	@test -n "$(BUNDLE)" || (echo "BUNDLE=/path/to/enable-ai-update is required" >&2; exit 2)
	$(BIN)/python scripts/validate_update_bundle.py "$(BUNDLE)"

usb-update-image-apply: venv
	@test -n "$(IMAGE)" || (echo "IMAGE=/path/to/hub.img is required" >&2; exit 2)
	@test -n "$(BUNDLE)" || (echo "BUNDLE=/path/to/enable-ai-update is required" >&2; exit 2)
	@test -n "$(ARCH)" || (echo "ARCH=arm64 or ARCH=x86_64 is required" >&2; exit 2)
	@test -n "$(LOG)" || (echo "LOG=/path/to/apply-log.json is required" >&2; exit 2)
	cmd="$(BIN)/python scripts/apply_update_bundle_to_image.py --image $(IMAGE) --bundle $(BUNDLE) --architecture $(ARCH) --output-log $(LOG)"; \
	if [ -n "$(PUBLIC_KEY)" ]; then cmd="$$cmd --public-key $(PUBLIC_KEY)"; fi; \
	if [ -n "$(BUILD_RECORD)" ]; then cmd="$$cmd --build-record $(BUILD_RECORD)"; fi; \
	if [ -n "$(SLOT_STATE)" ]; then cmd="$$cmd --slot-state-out $(SLOT_STATE)"; fi; \
	if [ -n "$(GRUBENV)" ]; then cmd="$$cmd --grubenv-out $(GRUBENV)"; fi; \
	if [ -n "$(APPLIED_AT)" ]; then cmd="$$cmd --applied-at $(APPLIED_AT)"; fi; \
	$$cmd

slot-rollback-simulate:
	$(PYTHON) scripts/simulate_slot_rollback.py $(SCENARIO)

firstboot-health-proof:
	$(PYTHON) scripts/firstboot_health_proof.py $(if $(SCENARIO),$(SCENARIO)) \
		--output measurements/wp1-firstboot-health/firstboot-health.json \
		--markdown measurements/wp1-firstboot-health/firstboot-health.md

reproducibility-proof-capture-plan:
	$(PYTHON) scripts/reproducibility_proof_capture_plan.py

reproducibility-proof-validate: venv
	@test -n "$(PROOF)" || (echo "PROOF=/path/to/proof.json is required" >&2; exit 2)
	@if [ -n "$(ROOT)" ]; then \
		$(BIN)/python scripts/validate_reproducibility_proof.py "$(PROOF)" --root "$(ROOT)"; \
	else \
		$(BIN)/python scripts/validate_reproducibility_proof.py "$(PROOF)"; \
	fi

tts-benchmark: venv
	$(BIN)/pip install --quiet -e '.[tts]'
	$(BIN)/python scripts/benchmark_piper_onnx.py \
		--model-file measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx \
		--config-file measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx.json \
		--output measurements/piper-en-us-ljspeech-medium/piper-en-us-ljspeech-medium-dev-mac-onnx.json

aws-benchmark-instances:
	scripts/aws_cpu_benchmark_instance.sh list

clean:
	rm -rf $(VENV) .pytest_cache
	find . -name __pycache__ -type d -exec rm -rf {} +
