.PHONY: build test
build:
	/usr/bin/python3 build.py

test:
	mkdir -p .build
	/bin/zsh -n ssh.zsh
	/usr/bin/python3 test.py
	/usr/bin/python3 test_build.py -v
	/usr/bin/python3 test_resident.py
	/usr/bin/python3 test_desktop.py -v
	/usr/bin/python3 test_workbench.py -v
	/usr/bin/python3 -m unittest discover -p "test_hosts.py" -v
	/usr/bin/python3 -m unittest discover -p "test_files.py" -v
	/usr/bin/python3 -m unittest discover -p "test_features.py" -v
	/usr/bin/python3 -m unittest discover -p "test_ecosystem.py" -v
	/usr/bin/python3 -m unittest discover -p "test_collab.py" -v
	/usr/bin/python3 -m unittest discover -p "test_companion.py" -v
	/usr/bin/python3 test_mac.py
	/bin/sh integration.sh
