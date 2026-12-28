#!/bin/bash
set -euo pipefail
[[ "$(uname -sm)" == "Darwin arm64" ]] || { echo '需要 Apple Silicon Mac。' >&2; exit 1; }
tools=$(cd "$(dirname "$0")" && pwd)
upstream=${1:?Specify pinned jetlink checkout}
models=${2:?Specify the directory of the three verified ONNX files}
[[ "$(git -C "$upstream" rev-parse HEAD)" == "c4261f1b319141aee654194625a6d95c15c33667" ]]
git -C "$upstream" diff --quiet HEAD -- JetlinkKit/Sources/JetlinkONNX
echo "346bbacddbf466d11821a3c315871ab4b5a62b78791f06690a0f4506705027b2  $models/Lat2V3-R3.onnx" | shasum -a 256 -c -
echo "eaa9ced0ec733f4cb79b105ff5ac8c02f6fa87d86c5ad69734c36dbc94c76f2c  $models/Lat2V3-JetLink.onnx" | shasum -a 256 -c -
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
# Only the graph encoder/decoder. No SwiftPM packages, binaries or telemetry.
git -C "$upstream" archive HEAD JetlinkKit/Sources/JetlinkONNX | tar -xf - -C "$stage"
xcrun swiftc -O -parse-as-library -package-name JetlinkKit -module-name JetlinkONNX \
  "$stage"/JetlinkKit/Sources/JetlinkONNX/*.swift "$tools/PrepareGraph.swift" -o "$stage/prepare"
"$stage/prepare" "$models/Lat2V3-JetLink.onnx" "$stage/whole" coreml
"$stage/prepare" "$models/Lat2V3-R3.onnx" "$stage/ane" ane
"$stage/prepare" "$models/Lat2V3-R3.onnx" "$stage/both" ane-both
