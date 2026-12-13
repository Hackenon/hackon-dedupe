#!/bin/sh
# Run once in each clone of this repo: turns on the secrets check in .githooks/
git config core.hooksPath .githooks
chmod +x .githooks/pre-commit
echo "Secrets check is on (core.hooksPath = .githooks)."
