"""Compare three Boomslang hosts. See README.md for setup."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import select
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HELLO = ("print(42)", "42")
CPU = ("print(sum(i*i for i in range(10000)))", "333283335000")


def measure(command, args):
    samples = {}
    start = time.perf_counter_ns()
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:

        def call(mode, workload):
            code, expected = workload
            print(mode, code, sep="\t", file=proc.stdin, flush=True)
            if not select.select([proc.stdout], [], [], 300)[0]:
                raise TimeoutError(f"{command[0]} timed out running {code}")
            line = proc.stdout.readline()
            duration, _, output = line.rstrip("\n").partition("\t")
            if output != expected:
                raise RuntimeError(f"{command[0]} expected {expected}, got {line!r}")
            return int(duration)

        try:
            call("reuse", HELLO)
            samples["startup"] = [time.perf_counter_ns() - start]
            for name, mode, case, warmup, count in [
                ("hello", "reuse", HELLO, args.warmup, args.samples),
                ("cpu", "reuse", CPU, args.warmup, args.samples),
                ("fresh", "fresh", HELLO, 1, args.fresh),
            ]:
                for _ in range(warmup):
                    call(mode, case)
                samples[name] = [call(mode, case) for _ in range(count)]
            proc.stdin.close()
            if proc.wait(timeout=60):
                raise RuntimeError(f"{command[0]} failed")
        finally:
            if proc.poll() is None:
                proc.kill()
    return samples


def digest(path):
    with path.open("rb") as f:
        if f.read(4) != b"\0asm":
            raise ValueError(f"{path} is not WASM. Check Git LFS.")
        f.seek(0)
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=ROOT / "core/target")
    parser.add_argument("--rust", type=Path, default=HERE / "target/release/bench-host")
    parser.add_argument(
        "--output", type=Path, default=HERE / "target/host-results.json"
    )
    for key, default in {"rounds": 3, "warmup": 30, "samples": 50, "fresh": 3}.items():
        parser.add_argument("--" + key, type=int, default=default)
    parser.add_argument(
        "--hosts",
        nargs="+",
        choices=["java", "rust", "python"],
        default=["java", "rust", "python"],
    )
    parser.add_argument(
        "--require-prewarm",
        action="store_true",
        help="Check asyncio in a raw instance before host bootstrap",
    )
    args = parser.parse_args()
    if min(args.rounds, args.warmup, args.samples, args.fresh) < 1:
        parser.error("counts must be positive")
    if len(set(args.hosts)) != len(args.hosts):
        parser.error("select each host only once")
    from boomslang._assets import wasm_path

    classes = args.core / "classes"
    wasm = (
        classes / "python/bin/boomslang.wasm" if "java" in args.hosts else wasm_path()
    )
    sha = digest(wasm)
    if "java" in args.hosts and digest(wasm_path()) != sha:
        parser.error("Python and Java WASM hashes differ")
    if args.require_prewarm:
        # The Rust host has no mounted filesystem and runs no guest bootstrap.
        # Check sys.modules before importing asyncio to exclude lazy loading.
        code = (
            "import sys; print('asyncio' in sys.modules, "
            "'boomslang_host.asyncio' in sys.modules, "
            "type(sys.modules['asyncio'].get_event_loop_policy()).__name__)"
        )
        probe = subprocess.run(
            [args.rust, wasm],
            input=f"reuse\t{code}\n",
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=300,
        )
        if (
            probe.stdout.strip().partition("\t")[2]
            != "True True BoomslangEventLoopPolicy"
        ):
            parser.error("WASM snapshot lacks the prewarmed asyncio policy")
    cp = (
        (args.core / "host-classpath.txt").read_text().strip()
        if "java" in args.hosts
        else ""
    )
    report = {
        "wasm_sha256": sha,
        "platform": platform.platform(),
        "python": sys.version,
        "java": subprocess.check_output(
            ["java", "-version"], stderr=subprocess.STDOUT, text=True
        )
        if "java" in args.hosts
        else None,
        "wasmtime_py": importlib.metadata.version("wasmtime"),
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "options": vars(args),
        "workloads": {"hello": HELLO, "cpu": CPU},
        "runs": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.pathsep.join([tmp, str(classes), cp])
        if "java" in args.hosts:
            subprocess.run(
                ["javac", "-cp", path, "-d", tmp, HERE / "HostBench.java"], check=True
            )
        hosts = args.hosts.copy()
        for i in range(args.rounds):
            root = Path(tmp) / str(i)
            commands = {
                "java": [
                    "java",
                    "-XX:+UnlockDiagnosticVMOptions",
                    "-XX:-DontCompileHugeMethods",
                    "-cp",
                    path,
                    "HostBench",
                    root,
                ],
                "rust": [args.rust, wasm],
                "python": [sys.executable, HERE / "python_host.py"],
            }
            for host in hosts:
                data = measure(commands[host], args)
                report["runs"].append({"host": host, "round": i + 1, "ns": data})
                args.output.write_text(json.dumps(report, indent=2, default=str) + "\n")
                print(
                    i + 1,
                    host,
                    "median ms",
                    {k: round(statistics.median(v) / 1e6, 4) for k, v in data.items()},
                    flush=True,
                )
            hosts.append(hosts.pop(0))
    print("host   case      n    median ms      p95 ms")
    for host in hosts:
        for case in ("startup", "fresh", "hello", "cpu"):
            values = sorted(
                n / 1e6
                for r in report["runs"]
                if r["host"] == host
                for n in r["ns"][case]
            )
            p95 = values[(95 * len(values) - 1) // 100]
            print(
                f"{host:6} {case:7} {len(values):3} {statistics.median(values):12.4f} {p95:11.4f}"
            )


if __name__ == "__main__":
    main()
