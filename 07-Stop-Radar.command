#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
exec bash 06-Radar.command --remove
