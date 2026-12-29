# Comparing Boomslang hosts

From the repository root on Linux or macOS, use the existing JDK 21 Maven
toolchain, Cargo, uv, rsync and Python 3.11 or newer. Set `BENCH_PYTHON` to
select a Python interpreter. Use a local runtime from `just resources` or
fetch a release matching the checkout.

```sh
just fetch-main-wasm
just prepare-host-bench
just bench-hosts --require-prewarm --rounds 1 --warmup 1 --samples 1 --fresh 1
just bench-hosts --require-prewarm --output /tmp/hosts.json
```

Preparation stages Python through `just python-stage`, performs a clean
Maven core build for Endive AOT, builds the release Rust runner, and installs
wasmtime-py in an isolated environment under `benchmarks/hosts/target`.
Repeat preparation after changing the runtime or Java or Rust sources.
The short first run primes compilation and stdlib caches. The tool leaves
caches intact between runs. Use an idle machine and the same environment.

The driver checks the SHA-256 of the Java and Python WASM files and gives
Rust the same artifact. Java requires the AOT machine. The optional
`--require-prewarm` check runs a raw Rust instance before timing to confirm
that Wizer loaded asyncio, the host bridge and the Boomslang loop policy.
It can warm Rust's compilation cache itself.

## Measurements

Each round launches one process per host, sequentially, rotating the
starting host. The driver checks the output of every call, including
warmups. Only startup includes pipe communication. Other timers run
inside each host and include result retrieval.

| Case | Timed work | Default per process |
| --- | --- | --- |
| startup | Process launch through first correct response to `print(42)` | 1 |
| fresh | Create guest, execute `print(42)`, collect output, close guest | 1 warmup, 3 samples |
| hello | Execute `print(42)` on an existing guest | 30 warmups, 50 samples |
| cpu | Execute `print(sum(i*i for i in range(10000)))` on that guest | 30 warmups, 50 samples |

Use `--hosts java rust python` to choose hosts and initial order. Change counts
with `--rounds` (default 3), `--fresh`, `--warmup` and `--samples`.
Increase warmups when studying JVM steady state. The summary pools samples
across processes and prints median and nearest-rank p95 in milliseconds.
With fewer than 20 samples, p95 is the maximum. Raw nanoseconds and run
metadata are saved after each process in `benchmarks/hosts/target/host-results.json`
unless overridden with `--output`.

Java runs through PythonExecutorFactory's worker thread and shares a root
directory across instances. Python uses the public Sandbox API, including
its filesystem setup and bootstrap. Rust is a minimal Wasmtime baseline
that calls the guest ABI with a fresh WASI context and no mounted stdlib,
extension handlers or timeout ticker. Unimplemented imports trap if used.
The workloads use only built-ins. These comparisons include differences
in host functionality and setup costs.
