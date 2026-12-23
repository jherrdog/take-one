#!/bin/bash
# Compiles the FCPXML builder on its own and validates its output against Apple's DTD.
# Then checks the audio writer keeps sync when the Mac is busy.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/selftest
xcrun swiftc -swift-version 5 -parse-as-library -o build/selftest/selftest \
  Sources/Model/Marker.swift Sources/Export/FCPXMLBuilder.swift Tests/selftest_main.swift
build/selftest/selftest > build/selftest/sample.fcpxml
cat build/selftest/sample.fcpxml
xmllint --noout --dtdvalid Tests/FCPXMLv1_9.dtd build/selftest/sample.fcpxml
echo "✓ Sample FCPXML is valid against the FCPXML 1.9 DTD"

# Audio sync: a busy moment must not shift the audio after it (Sources/Capture/Writers.swift).
xcrun swiftc -swift-version 5 -parse-as-library -o build/selftest/audio \
  Sources/Capture/Writers.swift Tests/audio_selftest.swift
build/selftest/audio build/selftest/audio.wav
