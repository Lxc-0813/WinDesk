.PHONY: build test
build:
	/usr/bin/python3 build.py

test:
	mkdir -p .build
	/bin/zsh -n ssh.zsh
	/usr/bin/python3 test.py
	/usr/bin/python3 test_resident.py
	/usr/bin/python3 test_mac.py
	/bin/sh integration.sh
