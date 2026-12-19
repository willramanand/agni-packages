#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
agni_bin="${AGNI_BIN:-${AGNI:-agni}}"

extra=()
jobs=4
skip_samples=0
tutorial_parity=0
skip_capi=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) extra+=(--release); shift ;;
    --jobs)
      [[ $# -ge 2 ]] || { printf 'missing value for --jobs\n' >&2; exit 2; }
      jobs="$2"; shift 2 ;;
    --tutorial-parity) tutorial_parity=1; shift ;;
    --skip-samples) skip_samples=1; shift ;;
    --skip-capi) skip_capi=1; shift ;;
    *) printf 'usage: check-linux.sh [--release] [--jobs N] [--skip-samples] [--skip-capi] [--tutorial-parity]\n' >&2; exit 2 ;;
  esac
done

if [[ "$jobs" -lt 1 ]]; then
  jobs=1
fi

if ! agni_bin="$(type -P -- "$agni_bin")" || [[ ! -x "$agni_bin" ]]; then
  printf '[check-linux] agni not found. Set AGNI_BIN or add agni to PATH.\n' >&2
  exit 1
fi
agni_bin="$(realpath -- "$agni_bin")"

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

printf '[check-linux] agni version: %s\n' "$("$agni_bin" --version)"
printf '[check-linux] parallel worker budget: jobs=%d\n' "$jobs"

# Stage 1: Parallel pre-flight checks
printf '[check-linux] Stage 1: pre-flight checks\n'
# Catalog verification runs even with --skip-samples and needs no Slang installation.
shader_manifest="$repo_root/tools/shaders/agni.toml"
shader_tool="$repo_root/tools/shaders/.agni/build/$profile_dir/rhift_shader"
"$agni_bin" build --offline --locked -j "$jobs" --manifest-path "$shader_manifest" "${extra[@]}"
"$agni_bin" test --offline --locked -j "$jobs" --manifest-path "$shader_manifest" "${extra[@]}"
(cd "$repo_root" && "$shader_tool" --catalog --verify-lock)
run_parallel_stage "Stage 1: Pre-flight (parallel)" "$jobs" \
  "test_gen_bindings.py" "python3 -I \"$repo_root/tests/test_gen_bindings.py\"" \
  "gen-bindings.py --verify-layout" "python3 -I \"$repo_root/tools/gen-bindings.py\" --verify-layout --agni \"$agni_bin\"" \
  "window-reject.py" "python3 -I \"$repo_root/window/tests/check-reject.py\" --agni \"$agni_bin\"" \
  "check-reject.py" "python3 -I \"$repo_root/tools/check-reject.py\" --agni \"$agni_bin\""

# Stage 2: Root rhift build + integration tests
manifest="$repo_root/agni.toml"
t0="$(date +%s)"
printf '[check-linux] agni build --offline --locked %s\n' "${extra[*]:-}"
"$agni_bin" build --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
record_timing "Stage 2a: rhift build" "$t0"

t0="$(date +%s)"
printf '[check-linux] agni test --offline --locked %s\n' "${extra[*]:-}"
if command -v xvfb-run >/dev/null 2>&1; then
  xvfb-run -a "$agni_bin" test --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
else
  "$agni_bin" test --offline --locked -j "$cpu_count" --manifest-path "$manifest" "${extra[@]}"
fi
record_timing "Stage 2b: rhift test" "$t0"

# Optional two-build Null comparison. Independent of the GPU sample stage.
if [[ "$tutorial_parity" -eq 1 ]]; then
  t0="$(date +%s)"
  printf '[check-linux] Stage 2c: ordered tutorial parity (release)\n'
  python3 -I "$repo_root/tests/tutorial_parity.py" --agni "$agni_bin"
  record_timing "Stage 2c: Ordered tutorial parity (release)" "$t0"
fi

# Stage 3: Parallel downstream builds (isolated .agni/ dirs)
extra_str="${extra[*]:-}"
build_pairs=()
if [[ "$skip_samples" -eq 0 ]]; then
  build_pairs+=(
    "rhift_shaders test" "\"$agni_bin\" test --offline --locked -j $build_jobs --manifest-path \"$repo_root/shaders/agni.toml\" $extra_str"
    "rhift_programs test" "\"$agni_bin\" test --offline --locked -j $build_jobs --manifest-path \"$repo_root/shaders/programs/agni.toml\" $extra_str"
    "sample_common build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/common/agni.toml\" $extra_str"
    "rhift_triangle build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/triangle/agni.toml\" $extra_str"
    "vortex_demo build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/vortex_demo/agni.toml\" $extra_str"
    "first_window build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/first_window/agni.toml\" $extra_str"
    "lit_shadow_3d build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/lit_shadow_3d/agni.toml\" $extra_str"
    "consumer_smoke build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/consumer_smoke/agni.toml\" $extra_str"
    "rhift_tutorials build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/samples/tutorials/agni.toml\" $extra_str"
  )
fi
if [[ "$skip_capi" -eq 0 ]]; then
  build_pairs+=(
    "rhift_capi build" "\"$agni_bin\" build --offline --locked -j $build_jobs --manifest-path \"$repo_root/capi/agni.toml\" $extra_str"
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
      xvfb-run -a "$agni_bin" test --offline --locked -j "$cpu_count" --manifest-path "$mf" "${extra[@]}"
    else
      "$agni_bin" test --offline --locked -j "$cpu_count" --manifest-path "$mf" "${extra[@]}"
    fi
  }
  run_sample_test "sample_common test" "$repo_root/samples/common/agni.toml"
  run_sample_test "rhift_triangle test" "$repo_root/samples/triangle/agni.toml"
  run_sample_test "vortex_demo test" "$repo_root/samples/vortex_demo/agni.toml"
  "$shader_tool" --verify-lock \
    --source "$repo_root/samples/first_window/shaders/triangle.slang" \
    --out "$repo_root/samples/first_window/src/shaders" --program triangle --vertex vs_main --fragment ps_main
  run_sample_test "rhift_window test" "$repo_root/window/agni.toml"
  run_sample_test "lit_shadow_3d test" "$repo_root/samples/lit_shadow_3d/agni.toml"
  first="$repo_root/samples/first_window/.agni/build/$profile_dir/first_window"
  if command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a "$first" --hidden
  else
    "$first" --hidden
  fi

  printf '[check-linux] consumer_smoke + rhift_tutorials\n'
  "$repo_root/samples/consumer_smoke/.agni/build/$profile_dir/consumer_smoke"
  "$repo_root/samples/tutorials/.agni/build/$profile_dir/rhift_tutorials"
  run_sample_test "rhift_tutorials test" "$repo_root/samples/tutorials/agni.toml"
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

  capi_out="$repo_root/capi/.agni/build/$profile_dir"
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
