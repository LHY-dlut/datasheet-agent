#!/bin/bash

uv sync --dev
docker compose -f docker-compose-base.yaml up -d --wait