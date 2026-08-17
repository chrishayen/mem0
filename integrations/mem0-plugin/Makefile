.PHONY: dev test check

PYTEST := uv run --no-project --with pytest python -m pytest

dev:
	MEM0_DEBUG=1 PYTHONWARNINGS=default $(PYTEST) -vv -s tests

test:
	$(PYTEST) -q tests

check:
	python3 -m compileall -q scripts
	$(PYTEST) -q tests
