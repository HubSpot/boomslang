import sys
from time import perf_counter_ns

from boomslang import Sandbox

with Sandbox() as reused:
    for line in sys.stdin:
        mode, code = line.rstrip("\n").split("\t", 1)
        start = perf_counter_ns()
        if mode == "fresh":
            with Sandbox() as guest:
                result = guest.execute(code)
        else:
            result = reused.execute(code)
        elapsed = perf_counter_ns() - start
        if result.exit_code:
            raise RuntimeError(result.stderr)
        print(elapsed, result.stdout.rstrip(), sep="\t", flush=True)
