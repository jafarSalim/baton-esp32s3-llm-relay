#!/bin/bash
# Compile the firmware with arduino-cli (esp32 core 3.x). Usage: ./build.sh [extra arduino-cli args]
set -e
cd "$(dirname "$0")"
python3 ../../scripts/build_web.py
arduino-cli compile --fqbn espressif:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc --build-path build "$@" .
