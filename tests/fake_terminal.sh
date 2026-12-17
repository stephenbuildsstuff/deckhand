#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# A stand-in terminal for tests: writes down what it was asked to run (and the launcher script's own text) and runs
# NOTHING, so a test can check that a preset was typed rather than executed.
log=${OPENSEASON_TEST_TERM:-/dev/null}
echo "argv: $*" >> "$log"
[ "$1" = "-e" ] && [ -f "$2" ] && { echo "--- script:"; cat "$2"; echo "--- end"; } >> "$log"
exit 0
