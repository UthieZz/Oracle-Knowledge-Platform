"""Lock cross-platform reliability of the run.py entrypoint.

Specifically: the legacy compiler mode must invoke the current Python
interpreter (sys.executable) rather than a hardcoded 'python3' string,
so the entrypoint remains reliable on Windows and other environments
where 'python3' is not on PATH.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Ensure repo root on path so we can import run
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import run  # noqa: E402


def test_compiler_mode_uses_sys_executable_not_python3():
    """Regression: run.py compiler must not hardcode 'python3'."""
    with patch("run.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        # Capture printed warning by redirecting stdout if needed; we mainly check the call
        run.run_compiler()

        assert mock_run.called, "expected subprocess.run to be called for the legacy compiler"
        args, kwargs = mock_run.call_args
        cmd = args[0] if args else kwargs.get("args", [])
        assert isinstance(cmd, (list, tuple)) and len(cmd) >= 2, f"unexpected cmd: {cmd!r}"
        assert cmd[0] == sys.executable, (
            f"expected sys.executable ({sys.executable}), got {cmd[0]!r}. "
            "Hardcoding 'python3' breaks Windows and some other environments."
        )
        assert "compile_data.py" in str(cmd[1])


def test_server_mode_uses_sys_executable():
    """Server mode must also use the current interpreter."""
    with patch("run.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        run.run_server()

        assert mock_run.called
        args, kwargs = mock_run.call_args
        cmd = args[0] if args else kwargs.get("args", [])
        assert cmd[0] == sys.executable
        assert "-m" in cmd
        assert any("okc.server.app" in str(part) for part in cmd)


def test_invalid_mode_raises_systemexit_via_argparse():
    """CLI must reject unknown modes cleanly."""
    with patch("sys.argv", ["run.py", "not-a-mode"]):
        with pytest.raises(SystemExit):
            run.main()
