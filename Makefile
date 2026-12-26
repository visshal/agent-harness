PYTHON ?= python3

.PHONY: help demo faces heels report test

help:
	@printf '%s\n' \
		'make demo    Run all four scripted agents in memory' \
		'make faces   Run Atlas and Sage' \
		'make heels   Run Loki and Hydra' \
		'make report  Write the results as JSON to standard output' \
		'make test    Run the offline tests'

faces: ARGS = --group faces
heels: ARGS = --group heels
report: ARGS = --json
demo faces heels report:
	@"$(PYTHON)" -m agent_harness $(ARGS)

test:
	"$(PYTHON)" -m unittest discover -s tests -v
