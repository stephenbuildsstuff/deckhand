#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# A made-up app for tests: writes down that it was started, with its arguments and whether Openseason's own SDL
# settings leaked into its environment (they must not), then exits.
echo "$* wmclass=${SDL_VIDEO_X11_WMCLASS:-unset} cwd=$(pwd)" >> "${OPENSEASON_TEST_LAUNCHED:-/dev/null}"
