#!/usr/bin/env bash
#
# Health check for the monitoring stack itself.
#
# Run this after `docker compose up -d`, and again any time someone says "the
# graphs look wrong". It checks the chain in the order the data flows, so the
# first failure is the actual cause rather than a downstream symptom:
#
#   config valid -> containers up -> SNMP reachable -> exporter returns metrics
#   -> Prometheus scraping -> rules loaded -> Grafana can query
#
# Usage:  ./scripts/verify_stack.sh [device_ip]
#
set -uo pipefail

PROM="${PROM_URL:-http://localhost:9090}"
GRAFANA="${GRAFANA_URL:-http://localhost:3000}"
SNMP_EXP="${SNMP_EXPORTER_URL:-http://localhost:9116}"
TEST_DEVICE="${1:-10.20.10.11}"
COMMUNITY="${SNMP_COMMUNITY:-public}"

pass=0; fail=0; warn=0
ok()   { printf '  \033[32m[ OK ]\033[0m %s\n' "$1"; pass=$((pass+1)); }
bad()  { printf '  \033[31m[FAIL]\033[0m %s\n' "$1"; fail=$((fail+1)); }
note() { printf '  \033[33m[WARN]\033[0m %s\n' "$1"; warn=$((warn+1)); }
hdr()  { printf '\n\033[1m== %s\033[0m\n' "$1"; }

need() { command -v "$1" >/dev/null 2>&1; }

# --------------------------------------------------------------------------
hdr "1. Configuration syntax"

if need docker; then
  if docker run --rm -v "$PWD/prometheus:/p:ro" --entrypoint promtool \
        prom/prometheus:v2.53.0 check config /p/prometheus.yml >/dev/null 2>&1; then
    ok "prometheus.yml parses"
  else
    bad "prometheus.yml is invalid — run: docker run --rm -v \"\$PWD/prometheus:/p:ro\" \\
             --entrypoint promtool prom/prometheus:v2.53.0 check config /p/prometheus.yml"
  fi

  rules_ok=1
  for f in prometheus/rules/*.rules.yaml; do
    docker run --rm -v "$PWD/prometheus:/p:ro" --entrypoint promtool \
        prom/prometheus:v2.53.0 check rules "/p/rules/$(basename "$f")" >/dev/null 2>&1 \
        || { bad "invalid rule file: $f"; rules_ok=0; }
  done
  [ "$rules_ok" -eq 1 ] && ok "alert and recording rules parse"
else
  note "docker not found — skipping promtool validation"
fi

# --------------------------------------------------------------------------
hdr "2. Containers"

if need docker; then
  for c in prometheus alertmanager snmp-exporter grafana blackbox-exporter; do
    state=$(docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null)
    case "$state" in
      running) ok "$c is running" ;;
      "")      bad "$c does not exist — did 'docker compose up -d' run?" ;;
      *)       bad "$c is $state — check: docker logs $c" ;;
    esac
  done
else
  note "docker not found — skipping container checks"
fi

# --------------------------------------------------------------------------
hdr "3. SNMP reachability to $TEST_DEVICE"

if need snmpget; then
  if out=$(snmpget -v2c -c "$COMMUNITY" -t 3 -r 1 "$TEST_DEVICE" \
             1.3.6.1.2.1.1.5.0 2>&1); then
    ok "SNMP responds: ${out#*= }"
  else
    bad "SNMP to $TEST_DEVICE failed. In order of likelihood: wrong community,
         a management ACL on the device (snmp-server community X RO <acl>),
         no route from this host to the management VLAN, or the device is down."
  fi
else
  note "snmpget not installed (dnf install net-snmp-utils) — skipping direct SNMP test"
fi

# --------------------------------------------------------------------------
hdr "4. snmp_exporter"

if need curl; then
  body=$(curl -sf --max-time 30 \
    "$SNMP_EXP/snmp?target=$TEST_DEVICE&module=if_mib&auth=public_v2" 2>/dev/null)
  if [ -z "$body" ]; then
    bad "snmp_exporter did not answer at $SNMP_EXP"
  elif printf '%s' "$body" | grep -q '^ifHCInOctets'; then
    n=$(printf '%s' "$body" | grep -c '^ifOperStatus')
    ok "snmp_exporter returned metrics for $n interfaces"
  else
    bad "snmp_exporter answered but returned no interface metrics.
         Almost always one of: the walk OID is missing from the module in
         snmp.yml, the community is wrong for this auth, or the device timed
         out mid-walk (lower max_repetitions)."
  fi
fi

# --------------------------------------------------------------------------
hdr "5. Prometheus"

if need curl; then
  if health=$(curl -sf --max-time 5 "$PROM/-/healthy" 2>/dev/null); then
    ok "Prometheus is healthy"

    if need python3; then
      targets=$(curl -sf --max-time 10 "$PROM/api/v1/targets?state=active" 2>/dev/null)
      summary=$(printf '%s' "$targets" | python3 -c '
import json,sys
try:
    data = json.load(sys.stdin)["data"]["activeTargets"]
except Exception:
    sys.exit(0)
down = [t for t in data if t["health"] != "up"]
print(len(data), len(down))
for t in down[:10]:
    print("   ", t["labels"].get("device", t["scrapeUrl"]), "->", t.get("lastError", "")[:90])
')
      read -r total ndown <<<"$(printf '%s' "$summary" | head -1)"
      if [ "${ndown:-1}" = "0" ]; then
        ok "all $total scrape targets are up"
      else
        bad "$ndown of $total scrape targets are down:"
        printf '%s\n' "$summary" | tail -n +2
      fi
    fi

    nrules=$(curl -sf "$PROM/api/v1/rules" 2>/dev/null | grep -o '"name"' | wc -l)
    if [ "$nrules" -gt 0 ]; then
      ok "rule groups loaded ($nrules rule entries)"
    else
      bad "no rules loaded — check rule_files glob in prometheus.yml"
    fi
  else
    bad "Prometheus is not answering at $PROM"
  fi
fi

# --------------------------------------------------------------------------
hdr "6. Alertmanager and Grafana"

if need curl; then
  curl -sf --max-time 5 "http://localhost:9093/-/healthy" >/dev/null 2>&1 \
    && ok "Alertmanager is healthy" || bad "Alertmanager is not answering"

  if curl -sf --max-time 5 "$GRAFANA/api/health" 2>/dev/null | grep -q '"database": *"ok"'; then
    ok "Grafana is healthy"
  else
    bad "Grafana is not answering at $GRAFANA"
  fi
fi

# --------------------------------------------------------------------------
hdr "7. Inventory drift"

if need python3; then
  if python3 scripts/gen_targets.py --check >/dev/null 2>&1; then
    ok "target files match the project 02 inventory"
  else
    note "target files are stale — run scripts/gen_targets.py"
  fi
fi

# --------------------------------------------------------------------------
printf '\n\033[1m%d passed, %d failed, %d warnings\033[0m\n' "$pass" "$fail" "$warn"
[ "$fail" -eq 0 ]
