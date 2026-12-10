.PHONY: dev down test lint migrate dbt-build
dev:        ## Boot the full local stack
	cp -n .env.example .env || true
	docker compose up --build
down:
	docker compose down
test:
	cd apps/api && pytest -q
	cd apps/web && npm test
lint:
	cd apps/api && ruff check src tests && ruff format --check src tests && mypy src
	cd apps/web && npm run lint && npm run typecheck
migrate:
	cd apps/api && alembic upgrade head
dbt-build:
	cd warehouse/dbt && dbt build
