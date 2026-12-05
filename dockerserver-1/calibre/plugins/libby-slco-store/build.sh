#!/usr/bin/env bash
# Build the calibre plugin zip from src/. Output: dist/libby-slco-store.zip
set -euo pipefail
cd "$(dirname "$0")"
rm -rf dist && mkdir -p dist
(cd src && zip -q -X -r ../dist/libby-slco-store.zip __init__.py libby_store.py plugin-import-name-libby_slco_store.txt)
unzip -l dist/libby-slco-store.zip
