#!/usr/bin/env bash

set -ex

cmake -G Ninja -B build -S .
cmake --build build
