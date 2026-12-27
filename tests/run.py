"""Run the tests in several processes; every test runs, as with `python3 -m unittest discover -s tests -v`.

    python3 tests/run.py                         all tests, one worker per available CPU
    python3 tests/run.py test_pdf                one module, class or test (dotted name)
    python3 tests/run.py --jobs 1                one worker
    python3 tests/run.py --shuffle 7             a random order that seed 7 repeats

A worker takes the next test when it is free. The tests of a class with
setUpClass stay together, so its fixture is built once, unless the class sets
SPLIT = True because its tests take much longer than its fixture. What a test
prints is shown under its name. A worker that dies fails the test it was running.
"""
import argparse
import importlib.util
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path
import py_compile
import random
import signal
import sys
import tempfile
import time
import unittest
import warnings

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills" / "reverse-document" / "scripts"
OUTCOMES = ("failures", "errors")
COUNTS = ("skipped", "expectedFailures", "unexpectedSuccesses")


def compile_sources():
    """Cache bytecode that is validated by source content, never by timestamp.

    The tests start the scripts many times, and each start compiled every module
    again. An edited source no longer matches its hash, so it is never run stale.
    """
    flags = (0b11).to_bytes(4, "little")
    for source in [*SCRIPTS.glob("*.py"), *TESTS.glob("*.py")]:
        try:
            data = source.read_bytes()
            head = importlib.util.MAGIC_NUMBER + flags + importlib.util.source_hash(data)
            target = Path(importlib.util.cache_from_source(str(source)))
            if target.is_file():
                with target.open("rb") as cached:
                    if cached.read(16) == head:
                        continue
            py_compile.compile(str(source), doraise=True,
                               invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        except (OSError, SyntaxError, ValueError, py_compile.PyCompileError):
            pass  # A read-only checkout runs uncached; a broken source fails in the test that imports it.


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def load(names):
    if str(TESTS) not in sys.path:
        sys.path.insert(0, str(TESTS))
    loader = unittest.TestLoader()
    return list(flatten(loader.loadTestsFromNames(names) if names else loader.discover(str(TESTS))))


def units(tests):
    """Indices that must run in one process, in order: a shared fixture's tests, otherwise one test."""
    groups = {}
    for index, test in enumerate(tests):
        cls = type(test)
        module = sys.modules.get(cls.__module__)
        if hasattr(module, "setUpModule") or hasattr(module, "tearDownModule"):
            key = cls.__module__
        elif any(getattr(cls, name).__func__ is not getattr(unittest.TestCase, name).__func__
                 for name in ("setUpClass", "tearDownClass")):
            key = index if getattr(cls, "SPLIT", False) else cls
        else:
            key = index
        groups.setdefault(key, []).append(index)
    return list(groups.values())


def worker(pipe, names, log, parent, tests=None):
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # The parent stops the workers.
    output = os.open(log, os.O_RDWR | os.O_TRUNC)
    os.dup2(output, 1)
    os.dup2(output, 2)
    if tests is None:
        tests = load(names)
    if not sys.warnoptions:
        warnings.simplefilter("default")
    while True:
        while not pipe.poll(1):
            if os.getppid() != parent:
                return
        expected = pipe.recv()
        if expected is None:
            return
        chosen = [tests[index] for index, _ in expected]
        if [test.id() for test in chosen] != [name for _, name in expected]:
            raise RuntimeError("the test files changed while the tests were running")
        with tempfile.TemporaryFile("w+", encoding="utf-8") as text:
            result = unittest.TextTestRunner(stream=text, verbosity=2)._makeResult()
            unittest.TestSuite(chosen).run(result)
            text.seek(0)
            lines = text.read()
        sys.stdout.flush()
        sys.stderr.flush()
        printed = os.pread(output, os.fstat(output).st_size, 0).decode("utf-8", "replace")
        os.ftruncate(output, 0)
        os.lseek(output, 0, os.SEEK_SET)
        report = {key: [(result.getDescription(test), trace) for test, trace in getattr(result, key)]
                  for key in OUTCOMES}
        report.update({key: len(getattr(result, key)) for key in COUNTS})
        report.update(run=result.testsRun, lines=lines + printed)
        pipe.send(report)


def run(names, jobs, seed, logs):
    tests = load(names)
    queue = units(tests)
    if seed is not None:
        random.Random(seed).shuffle(queue)
    # Forking keeps the imported tests. Elsewhere system libraries may not survive a fork.
    context = multiprocessing.get_context("fork" if sys.platform == "linux" else "spawn")
    totals = {key: [] for key in OUTCOMES} | dict.fromkeys(COUNTS, 0) | {"run": 0}
    queue.reverse()
    active = {}
    started = 0

    def start():
        nonlocal started
        started += 1
        log = Path(logs) / f"worker-{started}.log"
        log.touch()
        ours, theirs = context.Pipe()
        process = context.Process(target=worker, daemon=True, args=(
            theirs, names, str(log), os.getpid(), tests if context.get_start_method() == "fork" else None))
        process.start()
        theirs.close()
        return ours, process, log

    def give(ours, process, log):
        unit = queue.pop() if queue else None
        try:
            ours.send(unit and [(index, tests[index].id()) for index in unit])
        except OSError:
            pass  # The worker is gone; reading its pipe reports that.
        if unit:
            active[ours] = process, log, unit

    try:
        for _ in range(min(jobs, len(queue))):
            give(*start())
        while active:
            for ours in wait(list(active)):
                process, log, unit = active.pop(ours)
                try:
                    report = ours.recv()
                except (EOFError, OSError):
                    process.join()
                    running = ", ".join(tests[index].id() for index in unit)
                    trace = (f"the worker process ended with exit code {process.exitcode}\n"
                             + log.read_text(encoding="utf-8", errors="replace"))
                    totals["errors"].append((running, trace))
                    print(f"{running} ... ERROR", file=sys.stderr, flush=True)
                    if queue:
                        give(*start())
                    continue
                sys.stderr.write(report["lines"])
                sys.stderr.flush()
                for key in totals:
                    totals[key] += report[key]
                give(ours, process, log)
    finally:
        for child in multiprocessing.active_children():
            if active:  # Interrupted: do not wait for running tests.
                child.terminate()
            child.join()
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="modules, classes or tests to run instead of all")
    parser.add_argument("--jobs", type=int, default=0, help="worker processes (default: one per available CPU)")
    parser.add_argument("--shuffle", type=int, metavar="SEED", help="run in a random order")
    args = parser.parse_args()
    if args.jobs < 0:
        parser.error("--jobs must be 0 or more")
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    begin = time.perf_counter()
    compile_sources()
    # The workers' temporary files live here too, so an interrupted run leaves nothing behind.
    with tempfile.TemporaryDirectory(prefix="reverse-document-tests-", ignore_cleanup_errors=True) as scratch:
        os.environ["TMPDIR"] = tempfile.tempdir = scratch
        totals = run(args.names, args.jobs or cpus, args.shuffle, scratch)
    for flavour, key in (("ERROR", "errors"), ("FAIL", "failures")):
        for name, trace in totals[key]:
            print(f"{'=' * 70}\n{flavour}: {name}\n{'-' * 70}\n{trace}", file=sys.stderr)
    print(f"{'-' * 70}\nRan {totals['run']} tests in {time.perf_counter() - begin:.3f}s\n", file=sys.stderr)
    failed = bool(totals["errors"] or totals["failures"] or totals["unexpectedSuccesses"])
    details = [f"{label}={count}" for label, count in (
        ("failures", len(totals["failures"])), ("errors", len(totals["errors"])), ("skipped", totals["skipped"]),
        ("expected failures", totals["expectedFailures"]),
        ("unexpected successes", totals["unexpectedSuccesses"])) if count]
    verdict = "FAILED" if failed else "OK" if totals["run"] or totals["skipped"] else "NO TESTS RAN"
    print(verdict + (f" ({', '.join(details)})" if details else ""), file=sys.stderr)
    return 1 if failed else 0 if verdict == "OK" else 5


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
