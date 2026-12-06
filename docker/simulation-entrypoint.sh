#!/bin/sh
set -eu

scenario="${PHOS_SIMULATION_SCENARIO:-normal.json}"
case "$scenario" in
  /*) scenario_path="$scenario" ;;
  *) scenario_path="/app/simulation/scenarios/$scenario" ;;
esac

python -m robot.simulation prepare \
  --output /data/simulation.yaml \
  --scenario "$scenario_path" \
  --mcp-host 0.0.0.0
exec "$@"
