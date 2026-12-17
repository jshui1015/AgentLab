#!/bin/zsh
set -eu
cd "${0:A:h}/../.."

contents=AgentLab.app/Contents
mkdir -p "$contents/MacOS"

xcrun swiftc -parse-as-library -swift-version 5 \
  -module-cache-path "${TMPDIR:-/tmp}/agentlab-swift-modules" \
  scripts/macos/Launcher.swift \
  -o "$contents/MacOS/AgentLab"

cp scripts/macos/Info.plist "$contents/Info.plist"
codesign --force --sign - AgentLab.app
open -R AgentLab.app
