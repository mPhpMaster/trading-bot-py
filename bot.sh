#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRONTEND_DIR="$ROOT_DIR/frontend"
RUN_DIR="$ROOT_DIR/.run"
BACKEND_PID_FILE="$RUN_DIR/backend.pid"
FRONTEND_PID_FILE="$RUN_DIR/frontend.pid"
BACKEND_LOG="$RUN_DIR/backend.log"
FRONTEND_LOG="$RUN_DIR/frontend.log"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

mkdir -p "$RUN_DIR"

pick_python() {
  if [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
    echo "$ROOT_DIR/.venv/bin/python"
  elif [[ -x "$ROOT_DIR/.venv/Scripts/python.exe" ]]; then
    echo "$ROOT_DIR/.venv/Scripts/python.exe"
  elif command -v python3 >/dev/null 2>&1; then
    echo "python3"
  else
    echo "python"
  fi
}

is_pid_running() {
  local pid="$1"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

read_pid() {
  local file="$1"
  if [[ -f "$file" ]]; then
    tr -d '[:space:]' < "$file"
  fi
}

kill_by_port() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    local pids
    pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
    if [[ -n "$pids" ]]; then
      echo "$pids" | xargs kill -TERM 2>/dev/null || true
      sleep 1
      echo "$pids" | xargs kill -KILL 2>/dev/null || true
      return 0
    fi
  elif command -v fuser >/dev/null 2>&1; then
    fuser -k "${port}/tcp" 2>/dev/null && return 0 || true
  fi
  return 1
}

stop_service() {
  local name="$1"
  local pid_file="$2"
  local port="$3"
  local stopped=0

  local pid
  pid="$(read_pid "$pid_file" || true)"
  if [[ -n "$pid" ]] && is_pid_running "$pid"; then
    kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    sleep 1
    if is_pid_running "$pid"; then
      kill -KILL -- -"$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
    fi
    stopped=1
  fi
  rm -f "$pid_file"

  if kill_by_port "$port"; then
    stopped=1
  fi

  if [[ "$stopped" -eq 1 ]]; then
    echo "[STOP]  $name stopped (port $port)."
  else
    echo "[INFO]  $name was not running (port $port)."
  fi
}

start_all() {
  local py
  py="$(pick_python)"

  local bpid
  bpid="$(read_pid "$BACKEND_PID_FILE" || true)"
  if [[ -n "$bpid" ]] && is_pid_running "$bpid"; then
    echo "[INFO]  Backend already running on http://127.0.0.1:${BACKEND_PORT} (PID $bpid)."
  else
    (
      cd "$ROOT_DIR"
      nohup "$py" -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" --reload \
        >"$BACKEND_LOG" 2>&1 &
      echo $! >"$BACKEND_PID_FILE"
    )
    echo "[START] Backend started on http://127.0.0.1:${BACKEND_PORT} (PID $(read_pid "$BACKEND_PID_FILE"))."
  fi

  local fpid
  fpid="$(read_pid "$FRONTEND_PID_FILE" || true)"
  if [[ -n "$fpid" ]] && is_pid_running "$fpid"; then
    echo "[INFO]  Frontend already running on http://127.0.0.1:${FRONTEND_PORT} (PID $fpid)."
  else
    (
      cd "$FRONTEND_DIR"
      nohup npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT" \
        >"$FRONTEND_LOG" 2>&1 &
      echo $! >"$FRONTEND_PID_FILE"
    )
    echo "[START] Frontend started on http://127.0.0.1:${FRONTEND_PORT} (PID $(read_pid "$FRONTEND_PID_FILE"))."
  fi

  # Wait up to 6s for backend /api/health
  if command -v curl >/dev/null 2>&1; then
    for _ in {1..12}; do
      if curl -fsS "http://127.0.0.1:${BACKEND_PORT}/api/health" >/dev/null 2>&1; then
        echo "[READY] Dashboard: http://127.0.0.1:${FRONTEND_PORT} | API Docs: http://127.0.0.1:${BACKEND_PORT}/docs"
        return 0
      fi
      sleep 0.5
    done
  fi
  echo "[INFO]  Services launched. Check logs with: ./bot.sh logs"
}

stop_all() {
  stop_service "Backend" "$BACKEND_PID_FILE" "$BACKEND_PORT"
  stop_service "Frontend" "$FRONTEND_PID_FILE" "$FRONTEND_PORT"
}

show_status() {
  local bpid fpid
  bpid="$(read_pid "$BACKEND_PID_FILE" || true)"
  fpid="$(read_pid "$FRONTEND_PID_FILE" || true)"
  echo "=== Multi-Broker Trading Bot Status ==="
  if [[ -n "$bpid" ]] && is_pid_running "$bpid"; then
    echo "  Backend  (:${BACKEND_PORT})  : RUNNING (PID $bpid) -> http://127.0.0.1:${BACKEND_PORT}"
  else
    echo "  Backend  (:${BACKEND_PORT})  : STOPPED"
  fi
  if [[ -n "$fpid" ]] && is_pid_running "$fpid"; then
    echo "  Frontend (:${FRONTEND_PORT}) : RUNNING (PID $fpid) -> http://127.0.0.1:${FRONTEND_PORT}"
  else
    echo "  Frontend (:${FRONTEND_PORT}) : STOPPED"
  fi
}

show_logs() {
  echo "=== Backend Logs (last 30 lines) ==="
  [[ -f "$BACKEND_LOG" ]] && tail -n 30 "$BACKEND_LOG" || echo "(no backend logs yet)"
  echo ""
  echo "=== Frontend Logs (last 30 lines) ==="
  [[ -f "$FRONTEND_LOG" ]] && tail -n 30 "$FRONTEND_LOG" || echo "(no frontend logs yet)"
}

case "${1:-help}" in
  start)   start_all ;;
  stop)    stop_all ;;
  restart) stop_all; sleep 1; start_all ;;
  status)  show_status ;;
  logs)    show_logs ;;
  *)
    echo "Usage: ./bot.sh {start|stop|restart|status|logs}"
    show_status
    ;;
esac
