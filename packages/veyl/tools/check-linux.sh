#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
agni_bin="${AGNI_BIN:-${AGNI:-agni}}"

if ! agni_bin="$(type -P -- "$agni_bin")" || [[ ! -x "$agni_bin" ]]; then
  printf '[check-linux] agni not found. Set AGNI_BIN or add agni to PATH.\n' >&2
  exit 1
fi
agni_bin="$(realpath -- "$agni_bin")"

version="$("$agni_bin" --version)"
printf '[check-linux] agni: %s\n' "$version"

printf '[check-linux] agni check --offline --locked\n'
"$agni_bin" check --offline --locked --manifest-path "$repo_root/agni.toml"

printf '[check-linux] agni test --offline --locked (includes rhift::Vulkan + xvfb XCB + Wayland DesktopHost)\n'
if [[ -n "${WAYLAND_DISPLAY:-}" && -S "/mnt/wslg/runtime-dir/${WAYLAND_DISPLAY}" ]]; then
  XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir xvfb-run -a dbus-run-session -- "$agni_bin" test --offline --locked --manifest-path "$repo_root/agni.toml"
else
  xvfb-run -a dbus-run-session -- "$agni_bin" test --offline --locked --manifest-path "$repo_root/agni.toml"
fi

work_dir="$(mktemp -d /tmp/veyl_linux_check.XXXXXX)"
trap 'rm -rf "$work_dir"' EXIT

printf '[check-linux] building & running P6.1 + P6.2 suite (Debug)\n'
"$agni_bin" build "$repo_root/tools/veyl-linux-tests/main.agni" \
  --module-root "$repo_root/src" \
  --cache-root "$work_dir/cache-dbg" \
  -o "$work_dir/veyl_linux_dbg"
xvfb-run -a dbus-run-session -- "$work_dir/veyl_linux_dbg"

printf '[check-linux] building & running P6.1 + P6.2 suite (Release)\n'
"$agni_bin" build "$repo_root/tools/veyl-linux-tests/main.agni" \
  --module-root "$repo_root/src" \
  --cache-root "$work_dir/cache-rel" \
  --release \
  -o "$work_dir/veyl_linux_rel"
xvfb-run -a dbus-run-session -- "$work_dir/veyl_linux_rel"

if [[ -n "${WAYLAND_DISPLAY:-}" && -S "/mnt/wslg/runtime-dir/${WAYLAND_DISPLAY}" ]]; then
  printf '[check-linux] probing live WSLg Wayland compositor (%s)\n' "$WAYLAND_DISPLAY"
  wl_out="$(XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir xvfb-run -a dbus-run-session -- "$work_dir/veyl_linux_dbg")"
  printf '%s\n' "$wl_out"
  printf '%s\n' "$wl_out" | grep -q "WAYLAND_LIVE_OK"
fi

printf '[check-linux] building & running live cross-process D-Bus AT-SPI2 Lumen probe\n'
"$agni_bin" build "$repo_root/tools/veyl-atspi-probe/main.agni" \
  --module-root "$repo_root/src" \
  --cache-root "$work_dir/cache-probe" \
  -o "$work_dir/veyl_atspi_probe"
clang -std=c11 -Wall -Wextra -O2 "$repo_root/tests/linux/atspi_probe.c" -o "$work_dir/atspi_probe" -ldl

dbus-run-session -- bash -c '
  set -euo pipefail
  probe_srv="$1"
  probe_cli="$2"
  srv_out="$(mktemp)"
  "$probe_srv" > "$srv_out" &
  srv_pid=$!
  trap "kill $srv_pid 2>/dev/null || true; rm -f \"$srv_out\"" EXIT

  ready=0
  for _ in $(seq 1 100); do
    if grep -q "^READY=" "$srv_out" 2>/dev/null; then
      ready=1
      break
    fi
    sleep 0.05
  done
  if [[ "$ready" -ne 1 ]]; then
    echo "FAIL: veyl_atspi_probe did not become ready" >&2
    cat "$srv_out" >&2
    exit 1
  fi

  "$probe_cli"
  wait "$srv_pid"
  grep -q "ATSPI_ACTION:do_action:clear" "$srv_out"
  grep -q "ATSPI_ACTION:set_text:terminal" "$srv_out"
' _ "$work_dir/veyl_atspi_probe" "$work_dir/atspi_probe"

printf '[check-linux] ALL PASS\n'
