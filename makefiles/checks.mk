.PHONY: api-lint
api-lint: ## Run backend lint checks
	cd $(API_DIR) && uv run ruff check .

.PHONY: api-format-check
api-format-check: ## Check backend formatting
	cd $(API_DIR) && uv run ruff format --check .

.PHONY: stream-protocol-export
stream-protocol-export: ## Regenerate the checked-in agent stream protocol artifacts
	cd $(API_DIR) && uv run python -m scripts.export_stream_protocol

.PHONY: stream-protocol-check
stream-protocol-check: ## Check the agent stream protocol artifacts without writing files
	cd $(API_DIR) && uv run python -m scripts.export_stream_protocol --check

.PHONY: api-test
api-test: test-db ## Run backend tests against the local test database
	cd $(API_DIR) && TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/praxis_test uv run pytest -n $(API_TEST_WORKERS) --dist worksteal

.PHONY: api-migrations-check
api-migrations-check: local-env ## Check Alembic migration drift
	cd $(API_DIR) && $(API_ENV) uv run alembic check

.PHONY: evals
evals: ## Run opt-in live-model agent behavior evaluations
	cd $(API_DIR) && uv run python -m evals.run

.PHONY: web-check
web-check: ## Run the frontend local gate
	cd $(WEB_DIR) && pnpm check

.PHONY: isolation-driver-check
isolation-driver-check: ## Build and run the shared isolation driver tests in Docker
	docker build --target test -f $(ISOLATION_DRIVER_DIR)/Dockerfile -t praxis-isolation-driver-test $(ISOLATION_DRIVER_DIR)
	docker run --rm --init praxis-isolation-driver-test

.PHONY: media-renderer-check
media-renderer-check: ## Build and run the media renderer tests in Docker
	docker build --target test --build-context driver=$(ISOLATION_DRIVER_DIR) -f $(MEDIA_RENDERER_DIR)/Dockerfile -t praxis-media-renderer-test $(MEDIA_RENDERER_DIR)
	docker run --rm --init praxis-media-renderer-test

.PHONY: datascience-check
datascience-check: ## Build and run the data science service tests in Docker
	docker build --target test --build-context driver=$(ISOLATION_DRIVER_DIR) -f $(DATA_SCIENCE_DIR)/Dockerfile -t praxis-data-science-test $(DATA_SCIENCE_DIR)
	docker run --rm --init praxis-data-science-test

.PHONY: compute-check
compute-check: ## Build and run the compute service tests in Docker
	docker build --target test --build-context driver=$(ISOLATION_DRIVER_DIR) --build-context api=$(API_DIR) -f $(COMPUTE_DIR)/Dockerfile -t praxis-compute-test $(COMPUTE_DIR)
	docker run --rm --init praxis-compute-test

.PHONY: check
check: api-lint api-format-check stream-protocol-check api-migrations-check api-test web-check ## Run the main backend and frontend checks
