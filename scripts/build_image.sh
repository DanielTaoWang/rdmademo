#!/usr/bin/env bash
# Build the app image and its file: rdma-demo:latest, saved as a tar inside the booth bundle
# together with everything needed to run it offline.
#
#   bash scripts/build_image.sh
#
# Output: offline/rdma-demo-offline/ and offline/rdma-demo-offline.tar.gz (copy either to the booth machine).
set -euo pipefail
cd "$(dirname "$0")/.."

out=offline/rdma-demo-offline
rm -rf "$out"
mkdir -p "$out"

unset DEMO_IMAGE   # the bundle always carries rdma-demo:latest, which its compose file runs by default
docker compose build
docker save -o "$out/rdma-demo-image.tar" rdma-demo:latest

# The CSS the image was built with, which the bundle's compose mounts over the image's copy.
container=$(docker create rdma-demo:latest)
docker cp "$container:/app/frontend/dist/css" "$out/css"
docker rm "$container" >/dev/null

# Only what the booth needs, with the user guide as its README (the repo README is for developers).
cp deploy/offline/README.md deploy/offline/docker-compose.yml config.ram.yaml config.ssd.yaml "$out/"
cp -r documents "$out/"

tar -czf offline/rdma-demo-offline.tar.gz -C offline rdma-demo-offline
echo "bundle: $out ($(du -sh "$out" | cut -f1)), archive: offline/rdma-demo-offline.tar.gz ($(du -sh offline/rdma-demo-offline.tar.gz | cut -f1))"
