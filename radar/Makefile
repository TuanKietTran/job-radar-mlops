# From a repository checkout: make -f radar/Makefile test
# From a standalone radar source directory: make install test demo
RADAR_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VENV ?= $(RADAR_DIR)/.venv
PY ?= $(VENV)/bin/python
PIP ?= $(VENV)/bin/pip
PYTEST ?= $(VENV)/bin/pytest
PORT ?= 8000
.PHONY: install test check build serve worker demo migrate status docker docker-up docker-down
install:
	python3 -m venv $(VENV)
	$(PIP) install '$(RADAR_DIR)[dev,browser]'
test:
	$(PY) $(RADAR_DIR)/tests/run_smoke.py --root $(RADAR_DIR)
check:
	$(PY) $(RADAR_DIR)/tests/run_smoke.py --root $(RADAR_DIR) --validate
build:
	$(PY) -m build $(RADAR_DIR)
serve:
	$(PY) -m radar serve --host 127.0.0.1 --port $(PORT)
worker:
	$(PY) -m radar worker
demo:
	$(PY) -m radar demo --db :memory:
migrate:
	$(PY) -m radar migrate
status:
	$(PY) -m radar status
docker:
	cd $(RADAR_DIR) && docker build -t project-radar:0.1.0 .
docker-up:
	cd $(RADAR_DIR) && docker compose up --build -d
docker-down:
	cd $(RADAR_DIR) && docker compose down
