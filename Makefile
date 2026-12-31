PYTHON ?= python3

# build.py knows whether there is anything to do, and stops if somebody edited sshcfg by hand
.PHONY: sshcfg
sshcfg:
	$(PYTHON) build.py
