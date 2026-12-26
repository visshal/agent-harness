PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
CONFIG ?= examples/agents.yaml

.PHONY: help demo faces heels report test setup validate run diagram

help:
	@printf '%s\n' \
		'make demo    Run all four scripted agents in memory' \
		'make faces   Run Atlas and Sage' \
		'make heels   Run Loki and Hydra' \
		'make report  Write the results as JSON to standard output' \
		'make test    Run the offline tests' \
		'make setup   Install the optional YAML dependencies in .venv' \
		'make validate  Validate CONFIG=examples/agents.yaml without running agents' \
		'make run       Replay CONFIG=examples/agents.yaml in memory' \
		'make diagram   Rebuild the README preview (requires YAML support and Pillow)'

setup:
	@if [ ! -x .venv/bin/python ]; then "$(PYTHON)" -m venv .venv; fi
	.venv/bin/python -m pip install -e '.[yaml]'

validate: ARGS = --validate
validate run:
	@"$(PYTHON)" -m agent_harness --config "$$CONFIG" $(ARGS)

export CONFIG

faces: ARGS = --group faces
heels: ARGS = --group heels
report: ARGS = --json
demo faces heels report:
	@"$(PYTHON)" -m agent_harness $(ARGS)

test:
	"$(PYTHON)" -m unittest discover -s tests -v

diagram:
	"$(PYTHON)" -m docs.render_preview
