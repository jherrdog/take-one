#!/bin/bash
# Compiles the FCPXML builder on its own and validates its output against Apple's DTD.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/selftest
xcrun swiftc -swift-version 5 -parse-as-library -o build/selftest/selftest \
  Sources/Model/Marker.swift Sources/Export/FCPXMLBuilder.swift Tests/selftest_main.swift
build/selftest/selftest > build/selftest/sample.fcpxml
cat build/selftest/sample.fcpxml
xmllint --noout --dtdvalid Tests/FCPXMLv1_9.dtd build/selftest/sample.fcpxml
echo "✓ Sample FCPXML is valid against the FCPXML 1.9 DTD"
