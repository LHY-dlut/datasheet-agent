#!/bin/env bash

set -e

echo "building====="
docker compose build
echo "build success"
docker compose up -d --wait
echo "service up"
echo "update success"
