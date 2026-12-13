#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
crux_bin="${CRUX_LINUX_BIN:-/mnt/c/repos/cairn/.claude/worktrees/rhift-cc/build-linux-release/crux}"

extra=()
jobs=4
skip_samples=0
skip_capi=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) extra+=(--release); shift ;;
    --jobs)
      [[ $# -ge 2 ]] || { printf 'missing value for --jobs\n' >&2; exit 2; }
      jobs="$2"; shift 2 ;;
    --skip-samples) skip_samples=1; shift ;;
    --skip-capi) skip_capi=1; shift ;;
    *) printf 'usage: check-linux.sh [--release] [--jobs N] [--skip-samples] [--skip-capi]\n' >&2; exit 2 ;;
  esac
done

if [[ "$jobs" -lt 1 ]]; then
  jobs=1
fi

if [[ ! -x "$crux_bin" ]]; then
  printf '[check-linux] crux binary not found or not executable: %s\n' "$crux_bin" >&2
  exit 1
fi
cruxc_bin="$(dirname "$crux_bin")/cruxc"

profile_dir="dev"
if [[ ${#extra[@]} -gt 0 ]]; then
  profile_dir="release"
fi

cpu_count="$(nproc 2>/dev/null || echo 4)"
if [[ "$cpu_count" -lt 2 ]]; then cpu_count=4; fi
build_jobs=$(( cpu_count / (jobs < 4 ? jobs : 4) ))
if [[ "$build_jobs" -lt 2 ]]; then build_jobs=2; fi

total_start="$(date +%s)"
timing_lines=()

record_timing() {
  local label="$1"
  local t0="$2"
  local t1
  t1="$(date +%s)"
  timing_lines+=("$(printf '  %-40s %4ds' "$label" "$((t1 - t0))")")
}

# Run N commands concurrently (bounded by max_conc), buffering each job's output cleanly.
run_parallel_stage() {
  local stage_label="$1"
  local max_conc="$2"
  shift 2
  local -a names=()
  local -a cmds=()
  while [[ $# -ge 2 ]]; do
    names+=("$1")
    cmds+=("$2")
    shift 2
  done
  if [[ ${#names[@]} -eq 0 ]]; then return 0; fi

  local t0
  t0="$(date +%s)"
  local tmp_dir
  tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/rhift-linux-gate.XXXXXX")"
  local -a pids=()
  local -a logs=()
  local running=0
  local idx=0

  for idx in "${!names[@]}"; do
    local log="$tmp_dir/$idx.log"
    logs+=("$log")
    bash -c "${cmds[$idx]}" >"$log" 2>&1 &
    pids+=($!)
    running=$((running + 1))
    if [[ "$running" -ge "$max_conc" ]]; then
      wait -n || true
      running=$((running - 1))
    fi
  done

  local failed=0
  for idx in "${!names[@]}"; do
    local rc=0
    wait "${pids[$idx]}" || rc=$?
    printf '[check-linux] %s (exit=%d)\n' "${names[$idx]}" "$rc"
    cat "${logs[$idx]}"
    if [[ "$rc" -ne 0 && "$failed" -eq 0 ]]; then
      failed="$rc"
    fi
  done

  rm -rf "$tmp_dir"
  record_timing "$stage_label" "$t0"
  if [[ "$failed" -ne 0 ]]; then
    return "$failed"
  fi
}

printf '[check-linux] crux version: %s\n' "$("$crux_bin" --version)"
printf '[check-linux] parallel worker budget: jobs=%d\n' "$jobs"

# Stage 1: Parallel pre-flight checks
printf '[check-linux] Stage 1: pre-flight checks\n'
run_parallel_stage "Stage 1: Pre-flight (parallel)" "$jobs" \
  "test_gen_bindings.py" "python3 -I \"$repo_root/tests/test_gen_bindings.py\"" \
  "test_compile_shaders.py" "python3 -I \"$repo_root/tests/test_compile_shaders.py\"" \
  "compile-shaders.py --verify-lock" "python3 -I \"$repo_root/tools/compile-shaders.py\" --verify-lock" \
  "gen-bindings.py --verify-layout" "python3 -I \"$repo_root/tools/gen-bindings.py\" --verify-layout --crux \"$crux_bin\" --cruxc \"$cruxc_bin\"" \
  "check-reject.py" "python3 -I \"$repo_root/tools/check-reject.py\" --cruxc \"$cruxc_bin\""

# Stage 2: Root rhift build + integration tests
manifest="$repo_root/clynx.toml"
t0="$(date +%s)"
printf '[check-linux] crux build --offline --locked %s\n' "${extra[*]:-}"
"$crux_bin" build --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
record_timing "Stage 2a: rhift build" "$t0"

t0="$(date +%s)"
printf '[check-linux] crux test --offline --locked %s\n' "${extra[*]:-}"
if command -v xvfb-run >/dev/null 2>&1; then
  xvfb-run -a "$crux_bin" test --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
else
  "$crux_bin" test --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
fi
record_timing "Stage 2b: rhift test" "$t0"

# Stage 3: Parallel downstream builds (isolated .clynx/ dirs)
extra_str="${extra[*]:-}"
build_pairs=()
if [[ "$skip_samples" -eq 0 ]]; then
  build_pairs+=(
    "rhift_shaders test" "\"$crux_bin\" test --offline --locked -j $build_jobs --manifest-path \"$repo_root/shaders/clynx.toml\" $extra_str"
    "sample_common build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/common/clynx.toml\" $extra_str"
    "rhift_triangle build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/triangle/clynx.toml\" $extra_str"
    "vortex_demo build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/vortex_demo/clynx.toml\" $extra_str"
    "lit_shadow_3d build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/lit_shadow_3d/clynx.toml\" $extra_str"
    "consumer_smoke build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/consumer_smoke/clynx.toml\" $extra_str"
    "rhift_tutorials build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/tutorials/clynx.toml\" $extra_str"
  )
fi
if [[ "$skip_capi" -eq 0 ]]; then
  build_pairs+=(
    "rhift_capi build" "\"$crux_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/capi/clynx.toml\" $extra_str"
  )
fi
if [[ ${#build_pairs[@]} -gt 0 ]]; then
  printf '[check-linux] Stage 3: downstream package builds\n'
  run_parallel_stage "Stage 3: Downstream builds (parallel)" "$jobs" "${build_pairs[@]}"
fi

# Stage 4: Sample runtime & GPU tests
if [[ "$skip_samples" -eq 0 ]]; then
  t0="$(date +%s)"
  run_sample_test() {
    local label="$1"
    local mf="$2"
    printf '[check-linux] %s %s\n' "$label" "${extra[*]:-}"
    if command -v xvfb-run >/dev/null 2>&1; then
      xvfb-run -a "$crux_bin" test --offline --locked -j "$cpu_count" --manifest-path "$mf" "${extra[@]}"
    else
      "$crux_bin" test --offline --locked -j "$cpu_count" --manifest-path "$mf" "${extra[@]}"
    fi
  }
  run_sample_test "sample_common test" "$repo_root/samples/common/clynx.toml"
  run_sample_test "rhift_triangle test" "$repo_root/samples/triangle/clynx.toml"
  run_sample_test "vortex_demo test" "$repo_root/samples/vortex_demo/clynx.toml"
  run_sample_test "lit_shadow_3d test" "$repo_root/samples/lit_shadow_3d/clynx.toml"

  printf '[check-linux] consumer_smoke + rhift_tutorials\n'
  "$repo_root/samples/consumer_smoke/.clynx/build/$profile_dir/consumer_smoke"
  "$repo_root/samples/tutorials/.clynx/build/$profile_dir/rhift_tutorials"
  run_sample_test "rhift_tutorials test" "$repo_root/samples/tutorials/clynx.toml"
  record_timing "Stage 4: Sample runtime & GPU tests" "$t0"
fi

# Stage 5: C ABI verify + parallel host C/C++ builds + host tests
if [[ "$skip_capi" -eq 0 ]]; then
  if [[ ! -f "$repo_root/capi/include/rhift.h" ]]; then
    printf '[check-linux] rhift.h was not generated\n' >&2
    exit 1
  fi
  if grep -Eq 'Vk[A-Z]|PFN_vk|ID3D12|DXGI_' "$repo_root/capi/include/rhift.h"; then
    printf '[check-linux] internal Vulkan/D3D12/DXGI types leaked into capi/include/rhift.h\n' >&2
    exit 1
  fi
  t0="$(date +%s)"
  printf '[check-linux] rhift_capi --deny-panic-from manifest & allowlist verify\n'
  python3 -I "$repo_root/tools/check-capi-panic.py" --verify-manifest-only "${extra[@]}"
  record_timing "Stage 5a: C ABI panic manifest verify" "$t0"

  capi_out="$repo_root/capi/.clynx/build/$profile_dir"
  printf '[check-linux] Stage 5b: parallel C11 + C++20 + C++23 + fuzz compiles (%s)\n' "$profile_dir"
  run_parallel_stage "Stage 5b: C/C++ compiles (parallel)" 4 \
    "compile test_c11" "clang -std=c11 -pthread -Wall -Wextra -Werror -pedantic -I\"$repo_root/capi/include\" \"$repo_root/capi/tests/test_c11.c\" -L\"$capi_out\" -lrhift -Wl,-rpath,\"$capi_out\" -o \"$capi_out/test_c11\"" \
    "compile fuzz_capi" "clang -O2 -std=c11 -Wall -Wextra -Werror -pedantic -I\"$repo_root/capi/include\" \"$repo_root/capi/tests/fuzz_capi.c\" -L\"$capi_out\" -lrhift -Wl,-rpath,\"$capi_out\" -o \"$capi_out/fuzz_capi\"" \
    "compile test_cpp20" "clang++ -std=c++20 -fno-exceptions -Wall -Wextra -Werror -I\"$repo_root/capi/include\" \"$repo_root/capi/tests/test_cpp.cpp\" -L\"$capi_out\" -lrhift -Wl,-rpath,\"$capi_out\" -o \"$capi_out/test_cpp20\"" \
    "compile test_cpp23" "clang++ -std=c++23 -fno-exceptions -Wall -Wextra -Werror -I\"$repo_root/capi/include\" \"$repo_root/capi/tests/test_cpp.cpp\" -L\"$capi_out\" -lrhift -Wl,-rpath,\"$capi_out\" -o \"$capi_out/test_cpp23\""

  t0="$(date +%s)"
  "$capi_out/test_c11" "$repo_root"
  "$capi_out/fuzz_capi"
  "$capi_out/test_cpp20" "$repo_root"
  "$capi_out/test_cpp23" "$repo_root"
  record_timing "Stage 5c: C/C++ host tests + 1e6 fuzz" "$t0"
fi

total_end="$(date +%s)"
printf '\n[check-linux] === Timing Summary (%s) ===\n' "$profile_dir"
for line in "${timing_lines[@]}"; do
  printf '%s\n' "$line"
done
printf '  %-40s %4ds\n' "TOTAL" "$((total_end - total_start))"
printf '[check-linux] ALL PASS\n'
