#!/usr/bin/env bash

# Helper for typical test run - use build.sh first to build

set -ex

ctest --test-dir build -j20 --resource-spec-file ../test/resource.json --output-on-failure --repeat until-pass:5
