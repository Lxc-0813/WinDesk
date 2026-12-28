.PHONY: build test
build:
	/usr/bin/python3 build.py

test:
	/bin/zsh -n ssh.zsh
	/usr/bin/python3 test.py
	/bin/sh integration.sh
