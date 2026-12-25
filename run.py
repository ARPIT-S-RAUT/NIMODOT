"""Launch NIMODOT (Full-Stack Python Edition)."""
import sys


def _run_presentmon_bridge(port: int) -> int:
    """Elevated helper mode: streams PresentMon --output_stdout over 127.0.0.1:<port> (no locked CSV, no disk bloat)."""
    import socket
    import subprocess
    from nimodot.services.presentmon import SESSION_NAME, _stage_presentmon

    exe = _stage_presentmon()
    if exe is None:
        return 2

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(6.0)
    try:
        sock.connect(("127.0.0.1", port))
        sock.settimeout(None)
    except OSError:
        sock.close()
        return 3

    cmd = [
        str(exe),
        "--output_stdout",
        "--stop_existing_session",
        "--session_name",
        SESSION_NAME,
        "--no_console_stats",
    ]
    proc = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        if proc.stdout is None:
            return 4
        for raw_line in proc.stdout:
            if not raw_line:
                continue
            sock.sendall(raw_line)
    except OSError:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                pass
        try:
            subprocess.Popen(
                [str(exe), "--terminate_existing_session", "--session_name", SESSION_NAME],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000,
            )
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--presentmon-bridge":
        raise SystemExit(_run_presentmon_bridge(int(sys.argv[2])))
    from nimodot.main import main
    raise SystemExit(main())
