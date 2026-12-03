.PHONY: help lint lint-fix format test clean install pre-commit

# Override on Windows: make test PYTHON=.venv/Scripts/python.exe
PYTHON ?= python

help:
	@echo "Available commands:"
	@echo "  make install     - Install all dependencies"
	@echo "  make lint        - Run all linters"
	@echo "  make lint-fix    - Run linters and auto-fix issues"
	@echo "  make format      - Format all code"
	@echo "  make test        - Run tests with the 90% coverage gate (same as CI)"
	@echo "  make clean       - Clean cache files"
	@echo "  make pre-commit  - Install pre-commit hooks"

install:
	pip install -e ".[dev,django]"
	npm install
	pre-commit install

lint:
	@echo "Running Python linter..."
	ruff check .
	@echo "Running JavaScript linter..."
	npm run lint:js

lint-fix:
	@echo "Fixing Python issues..."
	ruff check --fix .
	@echo "Fixing JavaScript issues..."
	npm run lint:js:fix

format:
	@echo "Formatting Python..."
	ruff format .
	@echo "Formatting JavaScript/CSS..."
	npm run format

# Same command CI runs. `manage.py test` found no tests: they live in tests/ and use pytest.
test:
	PYTHONPATH=weather_app DJANGO_SETTINGS_MODULE=config.settings $(PYTHON) -m pytest tests/ -q \
		--cov=weather --cov-fail-under=90

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	find . -type d -name ".ruff_cache" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	rm -rf node_modules

pre-commit:
	pre-commit install
	@echo "Pre-commit hooks installed!"
