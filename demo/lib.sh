# Shared by the demo/start_*.sh scripts: source it, do not run it.

# wait_up URL LOG: wait up to 60 s until URL answers. If it does not, print the end of LOG and stop the script.
wait_up() {
  for _ in $(seq 1 60); do
    curl -s -m 2 "$1" >/dev/null && return 0
    sleep 1
  done
  echo "    $1 did not come up in 60 s. Last lines of $2:"
  tail -n 15 "$2" 2>/dev/null | sed 's/^/      /'
  exit 1
}

# restart_hr_site: always start recruit.demo fresh, so a pulled change in demo/hr/ is live.
restart_hr_site() {
  pkill -f "python -m demo.hr.site" 2>/dev/null && sleep 1
  nohup uv run python -m demo.hr.site > recordings/hr-site.log 2>&1 &
  wait_up "$HR/api/cases" recordings/hr-site.log
}
