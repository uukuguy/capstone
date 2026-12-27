.DEFAULT_GOAL := help

.PHONY: help setup setup-agent setup-capstone setup-capstone-app setup-simulator setup-pypsa setup-tools setup-workbench build-workbench build-capstone-app test-workbench test-capstone-app check-workbench install-pi auth-import-pi auth-login doctor capstone-client capstone-agent-run capstone-agent-case capstone-agent-pandapower-task capstone-agent-pandapower-test capstone-agent-pypsa-regional capstone-agent-pypsa-scigrid capstone-agent-pypsa-ac-dc capstone-agent-chat capstone-agent-serve capstone-app-dev capstone-local-rebuild test test-agent test-capstone-agent test-capstone-client test-makefile-application test-local-rebuild test-verification-targets test-inventory test-inventory-service test-inventory-domain test-inventory-pi test-pypsa test-simulator test-tools test-e2e validate validate-application validate-provider validate-thread-m5 test-kernel test-domain-package test-generic-tools check-types check-types-validation check-fast check-integration check-release check-runtime-risk check-package-boundaries check-application-boundaries check-protected-paths test-packages test-source-setup test-pi-capture-runtime list-pypsa-models install-pypsa-models list-pypsa-cases run-pypsa-case

help:
	@echo "Capstone commands"
	@echo "  make setup                 Install all local dependencies"
	@echo "  make doctor                Inspect local runtime readiness"
	@echo "  make capstone-client REQUEST=path  Run a registered pandapower or PyPSA client request"
	@echo "  make capstone-agent-run REQUEST=path  Run a registered application headlessly"
	@echo "  make capstone-agent-case CASE=id  Run one of the five catalog cases with the real Provider/LLM path"
	@echo "    CASE=pandapower-scripted-task | pandapower-scripted-test"
	@echo "    CASE=regional-demand-stress | scigrid-dispatch | ac-dc-interconnection"
	@echo "  make capstone-agent-pandapower-task  Run IEEE-39 潮流与线路筛查"
	@echo "  make capstone-agent-pandapower-test  Run IEEE-39 约束与单支路校核"
	@echo "  make capstone-agent-pypsa-regional   Run 区域负荷增长情景"
	@echo "  make capstone-agent-pypsa-scigrid     Run 德国输电网日内调度概览"
	@echo "  make capstone-agent-pypsa-ac-dc       Run AC/DC 跨区互联结构核查"
	@echo "  make capstone-agent-chat APPLICATION=id [MODE=provider] [CASE=id]  Open one interactive run"
	@echo "  make capstone-agent-serve [CAPSTONE_PORT=8766]  Start local HTTP/SSE sessions"
	@echo "  make capstone-app-dev [CAPSTONE_APP_HOST=0.0.0.0] [CAPSTONE_APP_PORT=5174]  Start the App dev server"
	@echo "  make capstone-local-rebuild  Rebuild and redeploy local API/worker from current source"
	@echo "  make capstone-demo-local-rebuild  Rebuild a separate local demo from its clean checkout"
	@echo "  make build-capstone-app    Build the Vercel-ready static App"
	@echo "  make test-capstone-app     Run focused App tests"
	@echo "  make build-workbench         Build packaged trajectory workbench assets"
	@echo "  make install-pi            Install the pinned Pi runtime"
	@echo "  make auth-import-pi        Import local Pi Codex OAuth to this project"
	@echo "  make auth-login            Log in to Pi Codex OAuth for this project"
	@echo "  make test                  Run all offline verification"
	@echo "  make test-inventory-service  Test the read-only inventory authority"
	@echo "  make test-inventory-domain   Test the inventory Domain Pack SPI"
	@echo "  make test-inventory-pi       Test unchanged generic Pi with inventory tools"
	@echo "  make test-inventory          Run all inventory reference-domain tests"
	@echo "  make list-pypsa-models       List registered PyPSA model assets and install state"
	@echo "  make install-pypsa-models    Install all six checked PyPSA example Networks"
	@echo "  make list-pypsa-cases        List local PyPSA business cases"
	@echo "  make run-pypsa-case CASE=... [DEMO=1 | INSTRUCTIONS=path]  Run a scripted PyPSA case"
	@echo "  make test-e2e              Run offline CLI and scripted Pi-to-gridctl scenarios"
	@echo "  make validate              Run deterministic WP-A validation"
	@echo "  make validate-application  Run provider-free generic application instantiation validation"
	@echo "  make validate-thread-m5    Run bounded provider-free Thread validation (origin/token from environment)"
	@echo "  make validate-thread-m11   Verify cloud-development dual-family Threads without Provider calls"
	@echo "  make validate-provider REQUEST=path  Validate a registered Provider request"
	@echo "  make check-application-boundaries  Verify generic application ownership boundaries"
	@echo "  Manual: docs/MANUAL-VALIDATION.md (human verification for every entry above)"

setup: setup-agent setup-capstone setup-capstone-app setup-simulator setup-pypsa setup-tools setup-workbench build-workbench

setup-agent:
	uv sync --project packages/pandapower-application

setup-capstone:
	uv sync --project packages/pandapower-application
	uv sync --project packages/capstone-agent
	uv sync --project packages/pypsa-agent

setup-capstone-app:
	npm ci --prefix packages/capstone-app

build-capstone-app:
	npm run build --prefix packages/capstone-app

test-capstone-app:
	npm test --prefix packages/capstone-app

capstone-app-dev:
	CAPSTONE_APP_ENVIRONMENT="$(if $(CAPSTONE_APP_ENVIRONMENT),$(CAPSTONE_APP_ENVIRONMENT),local-dev)" npm run dev --prefix packages/capstone-app -- --host "$(if $(CAPSTONE_APP_HOST),$(CAPSTONE_APP_HOST),0.0.0.0)" --port "$(if $(CAPSTONE_APP_PORT),$(CAPSTONE_APP_PORT),5174)"

capstone-local-rebuild:
	@./deploy/rebuild_local.sh

.PHONY: capstone-demo-local-rebuild
capstone-demo-local-rebuild:
	@bash ./deploy/rebuild_demo_local.sh

setup-simulator:
	uv sync --project packages/grid-simulator

setup-pypsa:
	uv sync --project packages/pypsa-sector-coupling-domain-pack
	uv sync --project packages/pypsa-capacity-planning-domain-pack
	uv sync --project packages/pypsa-power-operations-domain-pack

list-pypsa-models:
	uv run --project packages/pypsa-sector-coupling-domain-pack python -m pypsa_model_authority.model_library list

install-pypsa-models:
	uv run --project packages/pypsa-sector-coupling-domain-pack python -m pypsa_model_authority.model_library install --all

list-pypsa-cases:
	uv run --project packages/pypsa-power-operations-domain-pack python validation/pypsa_cases.py list

run-pypsa-case:
	@uv run --project packages/pypsa-power-operations-domain-pack python validation/pypsa_cases.py run "$(CASE)" $(if $(DEMO),--demo) $(if $(INSTRUCTIONS),--instructions "$(INSTRUCTIONS)")

capstone-client:
	@test -n "$(REQUEST)" || (echo "Usage: make capstone-client REQUEST=path" >&2; exit 2)
	@python3 tools/capstone_client.py --request "$(REQUEST)"

capstone-agent-run:
	@test -n "$(REQUEST)" || (echo "Usage: make capstone-agent-run REQUEST=path" >&2; exit 2)
	@uv run --project packages/capstone-agent capstone-agent run --request "$(REQUEST)"

capstone-agent-case:
	@test -n "$(CASE)" || (echo "Usage: make capstone-agent-case CASE=<registered-case-id>" >&2; exit 2)
	@request="validation/client/$(CASE).json"; \
	case "$(CASE)" in \
		pandapower-scripted-task) request="validation/client/pandapower-task.json" ;; \
		pandapower-scripted-test) request="validation/client/pandapower-test.json" ;; \
		regional-demand-stress) request="validation/client/pypsa-regional.json" ;; \
		scigrid-dispatch) request="validation/client/pypsa-scigrid.json" ;; \
		ac-dc-interconnection) request="validation/client/pypsa-ac-dc.json" ;; \
	esac; \
	test -f "$$request" || { echo "Unknown case or missing request: $(CASE)" >&2; exit 2; }; \
	$(MAKE) capstone-agent-run REQUEST="$$request"

capstone-agent-pandapower-task:
	@$(MAKE) capstone-agent-case CASE=pandapower-scripted-task

capstone-agent-pandapower-test:
	@$(MAKE) capstone-agent-case CASE=pandapower-scripted-test

capstone-agent-pypsa-regional:
	@$(MAKE) capstone-agent-case CASE=regional-demand-stress

capstone-agent-pypsa-scigrid:
	@$(MAKE) capstone-agent-case CASE=scigrid-dispatch

capstone-agent-pypsa-ac-dc:
	@$(MAKE) capstone-agent-case CASE=ac-dc-interconnection

capstone-agent-chat:
	@test -n "$(APPLICATION)" || (echo "Usage: make capstone-agent-chat APPLICATION=id [MODE=provider] [CASE=id]" >&2; exit 2)
	@uv run --project packages/capstone-agent capstone-agent chat --application "$(APPLICATION)" --mode "$(if $(MODE),$(MODE),provider)" $(if $(CASE),--case "$(CASE)") $(if $(PROVIDER),--provider "$(PROVIDER)") $(if $(MODEL),--model "$(MODEL)")

capstone-agent-serve:
	@uv run --project packages/capstone-agent capstone-agent serve --host 127.0.0.1 --port "$(CAPSTONE_PORT)"

setup-tools:
	npm ci --prefix packages/pi-capability-tools
	npm ci --prefix packages/pi-grid-tools

setup-workbench:
	npm ci --prefix packages/trajectory-workbench

build-workbench:
	npm run build --prefix packages/trajectory-workbench

test-workbench: check-workbench
	npm test --prefix packages/trajectory-workbench

check-workbench:
	npm run check --prefix packages/trajectory-workbench

install-pi:
	uv run --project packages/capstone-agent python tools/install_local_pi.py

.PHONY: install-agent-resources
install-agent-resources:
	uv run --project packages/capstone-agent python tools/install_agent_resources.py $(RESOURCE_INSTALL_ARGS)

auth-import-pi:
	uv run --project packages/capstone-agent capstone-agent auth-import-pi

auth-login:
	uv run --project packages/capstone-agent capstone-agent auth-login

doctor:
	uv run --project packages/pandapower-application python tools/doctor_local.py

CAPSTONE_PORT ?= 8766

test: test-agent test-simulator test-tools test-capstone-agent test-capstone-control test-model-capability-spi test-capstone-app test-capstone-client test-makefile-application test-local-rebuild test-verification-targets test-kernel test-domain-package test-generic-tools test-inventory test-pypsa test-workbench

.PHONY: test-capstone-control
test-capstone-control:
	uv run --project packages/capstone-agent pytest packages/capstone-control/tests -q

.PHONY: test-model-capability-spi
test-model-capability-spi:
	uv run --project packages/capstone-model-capability-spi pytest packages/capstone-model-capability-spi/tests -q

test-capstone-agent:
	uv run --project packages/capstone-agent pytest packages/capstone-agent/tests --ignore=packages/capstone-agent/tests/test_registered_workers.py -q

test-capstone-client:
	uv run --project packages/pandapower-application pytest tools/tests/test_capstone_client.py -q

test-makefile-application:
	bash tools/test_makefile_application.sh

test-local-rebuild: test-native-report
	bash tools/test_local_rebuild.sh
	bash tools/test_demo_local_rebuild.sh
	uv run --project packages/capstone-agent pytest tools/tests/test_deploy_entrypoint.py tools/tests/test_host_runtime_contract.py tools/tests/test_prepare_app_source.py tools/tests/test_local_build_cache_cleanup.py tools/tests/test_image_layer_order.py -q
	uv run --project packages/pandapower-application pytest tools/tests/test_dev_trial_deployment.py tools/tests/test_build_dev_trial.py tools/tests/test_user_data_compatibility.py tools/tests/test_capstone_manager.py tools/tests/test_install_user_local_version.py tools/tests/test_user_local_installer.py tools/tests/test_user_local_graph.py tools/tests/test_offline_provider_config.py tools/tests/test_openai_compatible_protocol.py tools/tests/test_user_local_offline.py -q

test-verification-targets:
	uv run --project packages/pandapower-application pytest tools/tests/test_verification_targets.py tools/tests/test_runtime_risk_exception.py tools/tests/test_projection_benchmark.py tools/tests/test_benchmark_optimization.py -q

.PHONY: benchmark-optimization
benchmark-optimization:
	uv run --project packages/pandapower-application python tools/benchmark_optimization.py --events 1000 10000 100000 --output runs/optimization/benchmarks/report.json

test-agent:
	uv run --project packages/pandapower-application python -m pytest packages/pandapower-application/tests --ignore=packages/pandapower-application/tests/e2e -q

test-inventory-service:
	uv run --project packages/inventory-reference-service pytest packages/inventory-reference-service/tests -q

test-inventory-domain:
	uv run --project packages/inventory-domain-pack pytest packages/inventory-domain-pack/tests --ignore=packages/inventory-domain-pack/tests/test_generic_pi_transport.py -q

test-inventory-pi:
	uv run --project packages/inventory-domain-pack pytest packages/inventory-domain-pack/tests/test_generic_pi_transport.py -q

test-inventory: test-inventory-service test-inventory-domain test-inventory-pi

test-pypsa:
	uv run --project packages/pypsa-sector-coupling-domain-pack pytest packages/pypsa-model-authority/tests packages/pypsa-network-modeling-domain-pack/tests packages/pypsa-sector-coupling-domain-pack/tests -q
	uv run --project packages/pypsa-capacity-planning-domain-pack pytest packages/pypsa-capacity-planning-domain-pack/tests -q
	uv run --project packages/pypsa-power-operations-domain-pack pytest packages/pypsa-power-operations-domain-pack/tests -q
	uv run --project packages/pypsa-power-operations-domain-pack pytest validation/test_pypsa_cases.py -q
	uv run --project packages/pypsa-agent pytest packages/pypsa-agent/tests -q

# Stable provider-free entry for authors copying the inventory Domain Pack pattern.
test-domain-pack-conformance: check-package-boundaries
	uv run --project packages/inventory-domain-pack pytest packages/inventory-domain-pack/tests/test_application_conformance.py packages/inventory-domain-pack/tests/test_http_authority_experiment.py packages/inventory-domain-pack/tests/test_generic_pi_transport.py -q

test-domain-package: check-package-boundaries
	uv run --project packages/pandapower-application pytest packages/pandapower-domain-pack/tests -q

test-kernel:
	uv run --project packages/pandapower-application pytest packages/capability-agent-kernel/tests -q

test-generic-tools:
	npm run check --prefix packages/pi-capability-tools
	npm test --prefix packages/pi-capability-tools

test-simulator:
	uv run --project packages/grid-simulator pytest packages/grid-simulator/tests -q

test-tools: check-runtime-risk test-issue-automation
	npm run check --prefix packages/pi-grid-tools
	npm test --prefix packages/pi-grid-tools

check-types: check-workbench
	uv run --project packages/pandapower-application pyright
	npm run check --prefix packages/capstone-app

check-types-validation:
	uv run --project packages/pandapower-application pyright -p pyrightconfig.validation.json

check-fast: check-package-boundaries check-types test

.PHONY: check-gateway-handoff
check-gateway-handoff:
	@test -n "$(DATA_GATEWAY_ROOT)" || (echo "Set DATA_GATEWAY_ROOT to a trusted, prepared checkout"; exit 2)
	uv run --project packages/capstone-agent python -I tools/harness_verification/gateway_replay.py "$(DATA_GATEWAY_ROOT)"

.PHONY: check-harness check-harness-lean check-harness-handoff check-harness-formal
TLA2TOOLS_JAR ?= runs/verification/tla2tools.jar
check-harness-lean:
	uv run --project packages/capstone-agent python tools/harness_verification/reader_delivery_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/research_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/turn_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/lean_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/version_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/reader_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/acceptance_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/reference_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/grid_case_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/product_delivery_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/national_features_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/requirement_delivery_check.py
	uv run --project packages/capstone-agent python tools/harness_verification/oscillation_policy_check.py

check-harness-handoff:
	uv run --project packages/capstone-agent python tools/harness_verification/reader_check.py
	uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_reader_handoff.py
	uv run --project packages/capstone-agent python tools/harness_verification/trace_replay.py --handoff "$(TLA2TOOLS_JAR)"

check-harness-formal: check-harness-lean
	uv run --project packages/capstone-agent python tools/harness_verification/check.py "$(TLA2TOOLS_JAR)"

check-harness: check-harness-formal
	OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --project packages/pandapower-application python -m pytest -q tools/tests/test_native_series.py
	uv run --project packages/capstone-agent python -m pytest -q \
		tools/tests/test_image_layer_order.py::test_native_image_includes_executor_fingerprint_sources \
		packages/capstone-agent/tests/test_general_pi_server.py::test_executor_revision_changes_when_the_published_v2_schema_changes \
		packages/capability-agent-kernel/tests/runtime/test_work_*.py \
		packages/capstone-agent/tests/test_stream_progress.py \
		packages/capstone-agent/tests/test_model_capability_context.py \
		packages/capstone-agent/tests/test_memory_pressure.py \
		packages/capstone-agent/tests/test_native_network_policy.py \
		packages/capstone-agent/tests/test_session_title_summary.py \
		packages/capstone-agent/tests/test_worker_wake.py \
		packages/capstone-agent/tests/test_registered_diagram_cache.py \
		packages/capstone-agent/tests/test_general_pi_server.py::test_event_acknowledgement_and_cancel_release_a_blocked_writer \
		packages/capstone-agent/tests/test_gateway_instance_dossier.py \
		packages/capstone-agent/tests/test_gateway_readonly_invoke.py::test_bad_profile_cannot_fall_back_to_legacy_memory_through_http \
		packages/capstone-agent/tests/test_instance_access.py \
		packages/capstone-agent/tests/test_gateway_connections.py \
		packages/capstone-agent/tests/test_native_work.py \
		packages/capstone-agent/tests/test_directory_batch.py \
		packages/capstone-agent/tests/test_progressive_conversation.py \
		packages/capstone-agent/tests/test_gateway_trace_pages.py \
		packages/capstone-agent/tests/test_formal_entry_and_delivery_gate.py \
		packages/capstone-agent/tests/test_workbench_llm_profiles.py \
		packages/capstone-agent/tests/test_work_selection.py \
		packages/capstone-agent/tests/test_work_progress.py \
		packages/capstone-agent/tests/test_reader_update.py \
		packages/capstone-agent/tests/test_reader_handoff.py \
		packages/capstone-agent/tests/test_instruction_*.py \
		packages/capstone-agent/tests/test_native_instruction_transport.py \
		packages/capstone-agent/tests/test_thread_work_execution.py \
		packages/capstone-agent/tests/test_terminal_transition.py \
		packages/capstone-agent/tests/test_main_chain_context.py \
		packages/capstone-agent/tests/test_thread_postgres.py \
		packages/capstone-agent/tests/test_thread_management.py \
		packages/capstone-agent/tests/test_alignment_memory.py \
		packages/capability-agent-kernel/tests/application/test_answer_format.py \
		packages/capstone-agent/tests/test_enterprise_normal_chat.py \
		packages/capstone-agent/tests/test_answer_*.py
	node --test packages/capstone-agent/tests/fixtures/resource-reference-tools.test.mjs \
		packages/capstone-agent/tests/fixtures/tool-discovery.test.mjs \
		packages/capstone-agent/tests/fixtures/tool-composition.test.mjs \
		packages/capstone-agent/tests/fixtures/data-gateway-research.test.mjs \
		packages/capstone-agent/tests/fixtures/enterprise-graph-state.test.mjs \
		packages/capstone-agent/tests/fixtures/enterprise-graph-runtime.test.mjs \
		packages/capstone-agent/tests/fixtures/general-sdk-graph.test.mjs \
		packages/capstone-agent/tests/native-work-context.test.mjs \
		packages/capstone-agent/tests/general-sdk-capacity.test.mjs \
		packages/capstone-agent/tests/resource-range-sdk.test.mjs
	npm test --prefix packages/capstone-app -- src/CapstoneAssistantThread.test.tsx src/MarkdownContent.test.tsx src/csvMarkdown.test.tsx \
		src/threadWorkProtocol.test.ts src/ThreadWorkExecution.test.tsx src/readerAdmission.test.ts src/InstructionMarkers.test.ts \
		src/AnswerResultView.test.tsx

# Local edits require explicit affected checks, not a release aggregate.
.PHONY: check-iteration check-pr test-registered-workers test-pandapower-application
check-iteration:
	@test -n "$(CHECK_TARGETS)" || (echo "Use CHECK_TARGETS='test-capstone-app' or affected checks" >&2; exit 2)
	@$(MAKE) $(CHECK_TARGETS)

# Verify the formal applications. The retired compatibility CLI suite remains
# in check-release while its shared runtime code is moved to its owning layer.
check-pr: check-package-boundaries check-types test-pandapower-application test-simulator test-tools test-capstone-agent test-capstone-control test-model-capability-spi test-capstone-app test-capstone-client test-local-rebuild test-verification-targets test-kernel test-domain-package test-generic-tools test-inventory test-pypsa test-workbench test-registered-workers

test-pandapower-application:
	uv run --project packages/pandapower-application python -m pytest packages/pandapower-application/tests --ignore=packages/pandapower-application/tests/e2e --ignore=packages/pandapower-application/tests/cli --ignore=packages/pandapower-application/tests/compat --ignore=packages/pandapower-application/tests/test_console_target.py --ignore=packages/pandapower-application/tests/contract/test_application_instantiation_baseline.py -q

test-registered-workers:
	uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_registered_workers.py -q

test-pi-capture-runtime:
	node tools/test_pi_capture_runtime.mjs --wrapper generic --mode success
	node tools/test_pi_capture_runtime.mjs --wrapper generic --mode failure
	node tools/test_pi_capture_runtime.mjs --wrapper grid --mode success
	node tools/test_pi_capture_runtime.mjs --wrapper grid --mode failure

check-integration: test-pi-capture-runtime test-e2e validate validate-application

.PHONY: test-capstone-agent-native test-native-presentation test-native-report
test-capstone-agent-native:
	node --test packages/capstone-agent/tests/*.test.mjs packages/capstone-agent/tests/fixtures/*.test.mjs

test-native-report:
	uv run --project packages/pandapower-application --with pillow==12.3.0 --with python-pptx==1.0.2 python -m pytest tools/tests/test_native_report.py -q

test-native-presentation: test-native-report
	uv run --project packages/pandapower-application --with pillow==12.3.0 --with python-pptx==1.0.2 python -m pytest tools/tests/test_presentation_library_render.py tools/tests/test_native_presentation.py -q

check-release: check-harness-formal check-fast check-integration test-packages test-source-setup test-capstone-agent-native test-native-presentation

# Manual Issue work. These commands never start a timer or unattended worker.
.PHONY: issues-doctor issues-scan issues-show issues-context issues-create issues-prepare-image issues-triage issues-begin issues-record-verification issues-complete issues-fix issues-retry issues-pause issues-status issues-release-status test-issue-automation
export ISSUE TASK_ID JUDGMENT PATHS_FILE RESULT_FILE ISSUE_TITLE BODY_FILE

issues-doctor:
	@python3 -m tools.issue_automation.cli doctor

issues-scan:
	@python3 -m tools.issue_automation.cli scan

issues-show:
	@python3 -m tools.issue_automation.cli show

issues-context:
	@python3 -m tools.issue_automation.cli context

issues-create:
	@python3 -m tools.issue_automation.cli create

issues-prepare-image:
	@python3 -m tools.issue_automation.cli prepare-image

issues-triage:
	@python3 -m tools.issue_automation.cli triage

issues-begin:
	@python3 -m tools.issue_automation.cli begin

issues-record-verification:
	@python3 -m tools.issue_automation.cli record-verification

issues-complete:
	@python3 -m tools.issue_automation.cli complete

issues-fix:
	@python3 -m tools.issue_automation.cli fix

issues-retry:
	@python3 -m tools.issue_automation.cli retry

issues-pause:
	@python3 -m tools.issue_automation.cli pause

issues-status:
	@python3 -m tools.issue_automation.cli status

issues-release-status:
	@python3 -m tools.issue_automation.cli release-status

test-issue-automation:
	@uv run --project packages/pandapower-application python -m pytest tools/tests/test_issue_automation*.py -q

check-runtime-risk:
	python3 tools/check_runtime_risk_exception.py

test-e2e:
	uv run --project packages/pandapower-application python -m pytest packages/pandapower-application/tests/e2e -q
	uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_registered_workers.py -q

validate: check-runtime-risk check-protected-paths
	uv run --project packages/pandapower-application python validation/run.py --mode offline --suite task-required --report runs/validation-offline.json
	uv run --project packages/pandapower-application python validation/run.py --mode scripted-pi --suite static-analysis-core --report runs/validation-scripted.json
	uv run --project packages/pandapower-application python validation/run.py --mode scripted-pi --suite static-analysis-full --report runs/validation-static-analysis-full.json
	python3 tools/capability_matrix.py --check

validate-application:
	uv run --project packages/pandapower-application python validation/run.py --mode application --suite application-instantiation --report runs/validation-application-instantiation.json

validate-thread-m5:
	PYTHONPATH=. uv run --project packages/capstone-agent python validation/run_m5.py

.PHONY: validate-thread-m11
validate-thread-m11:
	PYTHONPATH=. uv run --project packages/capstone-agent python validation/run_m11.py

validate-thread-m5-provider-free:
	mkdir -p runs/capstone-m5/provider-free
	PYTHONPATH=. uv run --project packages/pandapower-application python validation/run_m5_provider_free.py --application pandapower-static-analysis --root runs/capstone-m5/provider-free/pandapower
	PYTHONPATH=. uv run --project packages/pypsa-agent python validation/run_m5_provider_free.py --application pypsa-business-cases --root runs/capstone-m5/provider-free/pypsa

check-package-boundaries:
	python3 tools/check_package_boundaries.py

check-application-boundaries: check-package-boundaries

check-protected-paths:
	python3 tools/check_protected_paths.py \
		--config configs/runtime/application-instantiation-protected-paths.json

test-packages:
	bash tools/test_package_artifacts.sh

test-source-setup:
	bash tools/test_source_setup.sh

VALIDATION_SUITE ?= static-analysis-full

validate-provider:
	@test -n "$(REQUEST)" || (echo "Usage: make validate-provider REQUEST=path-to-provider-request.json" >&2; exit 2)
	uv run --project packages/capstone-agent capstone-agent run --request "$(REQUEST)"
