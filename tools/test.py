"""Runs the tests side by side: most of their time is waiting on the pretend printer.

    .venv/bin/python tools/test.py                      all of them
    .venv/bin/python tools/test.py tests/test_link.py   only these (any pytest arguments)

A batch that fails is run again, one test at a time, on its own. A test that
passes then is listed as shaky: it did not pass side by side, so look at it.
Every skipped test is named at the end, with the reason: nothing was tested there.
"""
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
AT_ONCE = int(os.environ.get("TESTS_AT_ONCE", 24))
BATCH = 6
LIMIT = 180         # seconds for one batch. The longest takes about 65
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
NAME_SKIPPED = "-rfEs", "--no-fold-skipped"       # -rfE is what pytest shows without being asked


def pytest(*arguments):
    run = subprocess.Popen([*PYTEST, *arguments], cwd=ROOT, text=True, start_new_session=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        text = run.communicate(timeout=LIMIT)[0]
    except subprocess.TimeoutExpired:
        os.killpg(run.pid, signal.SIGKILL)      # and any copies of the app it started
        text = run.communicate()[0] + f"\nSTUCK: stopped after {LIMIT} s: {arguments}"
    return run.returncode, text


def main():
    began = time.monotonic()
    code, listing = pytest("--collect-only", *(sys.argv[1:] or ["tests"]))
    names = [line for line in listing.splitlines() if re.match(r"\S+\.py::", line)]
    if code or not names:
        print(listing)
        return 1
    batches = [names[i:i + BATCH] for i in range(0, len(names), BATCH)]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(
            lambda batch: pytest("--durations=3", *NAME_SKIPPED, *batch), batches))

    passed = sum(int(n) for _, text in results for n in re.findall(r"(\d+) passed", text))
    skipped = sum(int(n) for _, text in results for n in re.findall(r"(\d+) skipped", text))
    unseen = [f"{name}: {line.partition(f'{name} - ')[2].removeprefix('Skipped: ')}"
              for batch, (_, text) in zip(batches, results) for name in batch
              for line in text.splitlines() if line.startswith(f"SKIPPED {name} - ")]
    if len(unseen) != skipped:
        unseen.append(f"{skipped} were skipped, but {len(unseen)} could be named here")
    slow = sorted(((float(s), name) for _, text in results
                   for s, name in re.findall(r"^([\d.]+)s \w+ +(.+)$", text, re.M)), reverse=True)
    failed, shaky = [], []
    for batch, (code, text) in zip(batches, results):
        if not code:
            continue
        print(text)
        for name in batch:
            code, again = pytest(name)
            if code:
                failed.append(name)
                print(again)
        if not any(name in failed for name in batch):
            shaky += re.findall(r"^(?:FAILED|ERROR) (\S+::.+?)(?: - .*)?$", text, re.M) or batch
    print("Slowest:", *(f"{seconds:6.1f} s  {name}" for seconds, name in slow[:5]), sep="\n  ")
    for label, some in (("SKIPPED", unseen), ("FAILED", failed),
                        ("SHAKY (passed when run alone)", shaky)):
        if some:
            print(f"{label}:", *some, sep="\n  ")
    print(f"{len(names)} tests: {passed} passed side by side, {skipped} skipped, {len(failed)} "
          f"failed, {len(shaky)} shaky, {time.monotonic() - began:.0f} s")
    return 1 if failed or shaky else 0


if __name__ == "__main__":
    sys.exit(main())
