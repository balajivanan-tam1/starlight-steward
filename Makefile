.PHONY: install export-reqs lint typecheck test hygiene schemas console web eval-adk tf-validate deploy-agents-cli verify-all

install:
	uv sync --extra dev

export-reqs:
	uv export --no-hashes --no-dev -o requirements.txt

lint:
	uv run ruff check .

typecheck:
	uv run mypy starlight_steward/ scripts/export_schemas.py scripts/check_public_hygiene.py tests/

test:
	uv run pytest --cov=starlight_steward --cov-report=term-missing

hygiene:
	uv run python scripts/check_public_hygiene.py

schemas:
	uv run python scripts/export_schemas.py --check

console:
	uv run starlight-console --demo-offline

web:
	uv run adk web .

eval-adk:
	uv run adk eval starlight_steward eval/golden_dataset.evalset.json --config_file_path eval/test_config.json

tf-validate:
	@if command -v terraform >/dev/null 2>&1; then \
		terraform fmt -check -recursive terraform/ && \
		terraform -chdir=terraform init -backend=false && \
		terraform -chdir=terraform validate; \
	else \
		echo "terraform CLI not installed locally; skipping local tf-validate (enforced strictly in GitHub Actions CI)."; \
	fi

deploy-agents-cli:
	uvx google-agents-cli deploy --dry-run

verify-all: hygiene schemas lint typecheck test tf-validate
	uv run starlight-console --demo-offline --auto-seal
