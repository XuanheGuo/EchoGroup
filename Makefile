.PHONY: install dev run check test docker-build docker-up docker-down lint

install:
	pip install .

dev:
	pip install -e ".[dev]"
	echogroup init --dev

run:
	echogroup run

check:
	echogroup check

test:
	pytest -q

docker-build:
	docker compose build

docker-up:
	docker compose up -d

docker-down:
	docker compose down

lint:
	python -m compileall adapters analyzer core echogroup modules main.py
