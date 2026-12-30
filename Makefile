.PHONY: up down logs test migrate seed backend-shell frontend-dev

up:
	docker compose up --build -d

down:
	docker compose down

reset:
	docker compose down -v
	docker compose up --build -d

logs:
	docker compose logs -f

test:
	docker compose exec backend pytest -v

migrate:
	docker compose exec backend python -m app.migrate

seed:
	docker compose exec backend python -m app.seed

frontend-dev:
	cd frontend && npm run dev
