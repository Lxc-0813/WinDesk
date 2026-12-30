.PHONY: build test
build:
	/usr/bin/python3 scripts/build.py

test:
	mkdir -p .build
	/bin/zsh -n scripts/ssh.zsh
	/bin/zsh -n scripts/install.zsh
	/usr/bin/python3 tests/test.py
	/usr/bin/python3 tests/test_build.py -v
	/usr/bin/python3 tests/test_resident.py
	/usr/bin/python3 tests/test_desktop.py -v
	/usr/bin/python3 tests/test_workbench.py -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_hosts.py" -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_files.py" -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_features.py" -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_ecosystem.py" -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_collab.py" -v
	/usr/bin/python3 -m unittest discover -s tests -p "test_companion.py" -v
	/usr/bin/python3 tests/test_mac.py
	/bin/sh tests/integration.sh
