.PHONY: install start doctor telegram format lint typecheck test check docker-build docker-up docker-down

install:
	bun install

start:
	bun start

doctor:
	bun run cli doctor

telegram:
	bun run telegram

format:
	bun run format

lint:
	bun run lint

typecheck:
	bun run typecheck

test:
	bun test

check: typecheck test lint doctor

docker-build:
	docker compose build

docker-up:
	docker compose up -d telegram

docker-down:
	docker compose down
