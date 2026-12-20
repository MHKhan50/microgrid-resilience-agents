.PHONY: install test lint format run docker

install:
	python -m pip install "pytest>=8.0" -r requirements-dev.txt
	python -m pip install -e .

test:
	python -m pytest -q

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

run:
	gridweave --help

docker:
	docker build -t microgrid-resilience-agents .
	docker run --rm microgrid-resilience-agents
