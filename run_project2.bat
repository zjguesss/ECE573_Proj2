@echo off
setlocal
set "PROJECT2_PY=python3"
python3 -c "import sys; sys.exit(sys.version_info < (3, 7))" >nul 2>&1
if not errorlevel 1 goto run
set "PROJECT2_PY=python"
python -c "import sys; sys.exit(sys.version_info < (3, 7))" >nul 2>&1
if not errorlevel 1 goto run
set "PROJECT2_PY=py -3"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 7))" >nul 2>&1
if not errorlevel 1 goto run
echo Python 3.7 or newer is required.
exit /b 1

:run
%PROJECT2_PY% -c "import sys; from pathlib import Path; f=Path(sys.argv[1]); body=f.read_text(encoding='utf-8-sig').split('\n# PROJECT2_PYTHON\n',1)[1]; exec(compile(body,str(f),'exec'),{'__name__':'__main__','__file__':str(f)})" "%~f0"
exit /b %errorlevel%

# PROJECT2_PYTHON
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "project2_local_results"
HOST = "127.0.0.1"
PORT = "7735"
TIMEOUT = 0.25
TRIAL_LIMIT = 900
FIELDS = ("task", "window_size", "mss_bytes", "loss_probability", "trial",
          "transfer_seconds", "client_timeouts", "server_drops")


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def planned_trials():
    settings = (
        [(1, n, 500, "0.05") for n in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024)]
        + [(2, 64, mss, "0.05") for mss in range(100, 1001, 100)]
        + [(3, 64, 500, f"{p / 100:.2f}") for p in range(1, 11)]
    )
    return [(*setting, trial) for setting in settings for trial in range(1, 6)]


def run_trial(trial, source, output, expected_hash, logs):
    task, window, mss, p, repeat = trial
    label = f"task{task}_n{window}_mss{mss}_p{p[-2:]}_run{repeat}"
    run_logs = logs / label
    if run_logs.exists():
        run_logs = logs / f"{label}_retry{time.time_ns()}"
    run_logs.mkdir()
    server_log = run_logs / "server.log"
    client_log = run_logs / "client.log"

    receiver_cmd = [sys.executable, "-u", str(ROOT / "server.py"), PORT, str(output), p]
    sender_cmd = [sys.executable, "-u", str(ROOT / "client.py"), HOST, PORT, str(source),
                  str(window), str(mss), "--timeout", str(TIMEOUT)]

    with server_log.open("w", encoding="utf-8") as receiver_output, subprocess.Popen(
        receiver_cmd, cwd=ROOT, stdout=receiver_output, stderr=subprocess.STDOUT
    ) as receiver:
        try:
            ready_by = time.monotonic() + 10
            while f"Listening on UDP port {PORT}" not in server_log.read_text(encoding="utf-8", errors="replace"):
                if receiver.poll() is not None or time.monotonic() >= ready_by:
                    raise RuntimeError(f"The server did not start. See {server_log}")
                time.sleep(0.05)

            with client_log.open("w", encoding="utf-8") as sender_output:
                sender = subprocess.run(sender_cmd, cwd=ROOT, stdout=sender_output,
                                        stderr=subprocess.STDOUT, timeout=TRIAL_LIMIT)
            if sender.returncode != 0:
                raise RuntimeError(f"The client stopped with an error. See {client_log}")
            if receiver.wait(timeout=10) != 0:
                raise RuntimeError(f"The server stopped with an error. See {server_log}")
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"The transfer did not finish. See {run_logs}") from error
        finally:
            if receiver.poll() is None:
                receiver.kill()

    client_text = client_log.read_text(encoding="utf-8", errors="replace")
    server_text = server_log.read_text(encoding="utf-8", errors="replace")
    matches = re.findall(r"^Transfer time = (\d+(?:\.\d+)?) seconds$", client_text, re.M)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one client transfer time. See {client_log}")
    if file_hash(output) != expected_hash:
        raise RuntimeError(f"The received file did not match the input. See {run_logs}")
    return (matches[0], client_text.count("Timeout, sequence number = "),
            server_text.count("Packet loss, sequence number = "))


def main():
    source = ROOT / "test_input.bin"
    for name in ("client.py", "server.py", source.name):
        if not (ROOT / name).is_file():
            raise RuntimeError(f"Put {name} next to this batch file.")
    if source.stat().st_size < 1_000_000:
        raise RuntimeError("Use a test_input.bin file of at least 1 MB.")

    trials = planned_trials()
    expected_hash = file_hash(source)
    metadata = {
        "network_setup": "Single Windows PC, loopback",
        "server_address": HOST,
        "udp_port": int(PORT),
        "input_name": source.name,
        "input_size_bytes": source.stat().st_size,
        "input_sha256": expected_hash,
        "client_script_sha256": file_hash(ROOT / "client.py"),
        "server_script_sha256": file_hash(ROOT / "server.py"),
        "retransmit_timeout_seconds": TIMEOUT,
        "planned_trials": len(trials),
    }

    RESULTS.mkdir(exist_ok=True)
    logs = RESULTS / "logs"
    logs.mkdir(exist_ok=True)
    csv_path = RESULTS / "trials.csv"
    metadata_path = RESULTS / "metadata.json"

    if metadata_path.exists():
        if json.loads(metadata_path.read_text(encoding="utf-8")) != metadata:
            raise RuntimeError("The files or settings changed. Rename the results folder to start fresh.")
    elif csv_path.exists():
        raise RuntimeError("metadata.json is missing. Rename the results folder to start fresh.")
    else:
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    if os.name == "nt" and not (RESULTS / "ping.txt").exists():
        with (RESULTS / "ping.txt").open("w", encoding="utf-8") as ping_log:
            subprocess.run(["ping.exe", "-4", "-n", "4", HOST], stdout=ping_log,
                           stderr=subprocess.STDOUT)

    completed = set()
    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8") as data:
            reader = csv.DictReader(data)
            if tuple(reader.fieldnames or ()) != FIELDS:
                raise RuntimeError(f"The CSV header is unexpected. See {csv_path}")
            for row in reader:
                completed.add((int(row["task"]), int(row["window_size"]), int(row["mss_bytes"]),
                               row["loss_probability"], int(row["trial"])))

    pending = [trial for trial in trials if trial not in completed]
    with tempfile.TemporaryDirectory(prefix="project2-receiver-") as temporary:
        with csv_path.open("a", newline="", encoding="utf-8") as data:
            writer = csv.writer(data)
            if data.tell() == 0:
                writer.writerow(FIELDS)
                data.flush()
            for index, trial in enumerate(pending, len(trials) - len(pending) + 1):
                task, window, mss, p, repeat = trial
                print(f"[{index}/{len(trials)}] Task {task}, N={window}, MSS={mss}, p={p}, "
                      f"trial {repeat}", flush=True)
                output = Path(temporary) / "received.bin"
                result = run_trial(trial, source, output, expected_hash, logs)
                writer.writerow((*trial, *result))
                data.flush()
                print(f"    {result[0]} seconds, file verified", flush=True)
                output.unlink()

    print(f"All {len(trials)} trials are saved in {RESULTS}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Run the batch file again to continue.", file=sys.stderr)
        sys.exit(130)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        print("Completed trials are saved. Run the batch file again to continue.",
              file=sys.stderr)
        sys.exit(1)
