#!/bin/sh
# Is the whole chain alive? Metrics -> Prometheus -> Grafana, with the alert rules loaded.
try() { # try <what> <address> <text it must hold>
  for _ in $(seq 60); do curl -fsS "$2" 2>/dev/null | grep -q "$3" && echo "ok: $1" && return; sleep 1; done
  echo "FAILED: $1"; exit 1
}
try "metrics" "http://localhost:9105/metrics" '^assistant_emails{action="draft"}'
try "Prometheus reads them" "http://localhost:9090/api/v1/query?query=assistant_runs" '"value":'
try "alert rules" "http://localhost:9090/api/v1/rules" 'DraftHasUnknownNumber'
try "Grafana reads Prometheus" "http://localhost:3000/api/datasources/proxy/uid/prometheus/api/v1/query?query=assistant_runs" '"value":'
try "dashboard" "http://localhost:3000/api/dashboards/uid/assistant" 'Email answer assistant'
