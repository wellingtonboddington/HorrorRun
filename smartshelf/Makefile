# Smart Shelf - one-command reproduction.  Windows users: use run.py instead (same steps).
PY ?= python3

.PHONY: all reproduce quick test core scenarios tune mc figures report viewer dashboard clean

all: reproduce

core:
	$(MAKE) -C core_c

test: core
	$(PY) -m pytest -q

scenarios: core
	$(PY) -m experiments.run_scenarios 10

# Re-tuning changes the frozen thresholds' evidence; only run it deliberately.
tune: core
	$(PY) -m experiments.tune 200

mc: core
	$(PY) -m experiments.run_all

figures:
	$(PY) -m experiments.figures

report:
	$(PY) -m experiments.make_report

viewer: core
	$(PY) -m experiments.make_viewer

camera: core
	$(PY) -m experiments.camera_study

reproduce: test scenarios mc camera figures report viewer

quick: core
	$(PY) -m pytest -q
	$(PY) -m experiments.run_all --quick
	$(PY) -m experiments.figures
	$(PY) -m experiments.make_report

dashboard:
	$(PY) -m dashboard.server

clean:
	$(MAKE) -C core_c clean
