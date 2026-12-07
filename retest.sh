#!/usr/bin/env bash

# Helper for typical test run - after tests have already failed

set -ex

ctest --test-dir build -j 20 --resource-spec-file ../test/resource.json --output-on-failure --rerun-failed
