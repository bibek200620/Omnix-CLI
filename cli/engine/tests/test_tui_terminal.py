"""Exercise the Python and native terminal entry points in a POSIX pseudo-terminal."""

from __future__ import annotations

import codecs
import errno
import json
import os
import select
import struct
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pyte
import pytest

from omnix_cli.core.state_manager import StateManager
from omnix_cli.schemas.memory import ConversationEntry, ConversationRole
from omnix_cli.tui.runner import command_environment

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX PTY integration coverage")


class Terminal:
    def __init__(
        self,
        workspace: Path,
        columns: int,
        rows: int,
        argv: list[str],
        env: dict[str, str],
    ) -> None:
        import fcntl
        import pty
        import termios

        self.master, self.slave = pty.openpty()
        self.original_mode = termios.tcgetattr(self.slave)
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        self.screen = pyte.Screen(columns, rows)
        self.stream = pyte.Stream(self.screen)
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            self.process = subprocess.Popen(
                argv,
                stdin=self.slave,
                stdout=self.slave,
                stderr=self.slave,
                cwd=workspace,
                env={**env, "TERM": "xterm-256color"},
                start_new_session=True,
            )
        except OSError:
            os.close(self.master)
            os.close(self.slave)
            raise

    @property
    def text(self) -> str:
        return "\n".join(self.screen.display)

    def send(self, value: bytes) -> None:
        os.write(self.master, value)

    def wait(
        self,
        predicate: Callable[[], bool],
        timeout: float = 8,
        *,
        description: str = "Terminal condition",
    ) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.05)[0]:
                data = os.read(self.master, 65536)
                self.stream.feed(self.decoder.decode(data))
            if predicate():
                self.drain()
                return
            if self.process.poll() is not None:
                break
        raise AssertionError(
            f"{description} not reached (process status: {self.process.poll()}):\n{self.text}"
        )

    def drain(self) -> None:
        # A real terminal consumes the complete frame continuously, including SGR.
        # Do not resize our emulator halfway through an unread escape sequence.
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline and select.select([self.master], [], [], 0.06)[0]:
            self.stream.feed(self.decoder.decode(os.read(self.master, 65536)))

    def resize(self, columns: int, rows: int) -> None:
        import fcntl
        import signal
        import termios

        self.drain()
        self.screen.resize(rows, columns)
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        self.process.send_signal(signal.SIGWINCH)

    def wait_for_exit(self) -> int:
        # Keep consuming the final redraw/terminal restoration; PTY buffers are small.
        self.wait(lambda: self.process.poll() is not None, timeout=5)
        return self.process.wait(1)

    def assert_mode_restored(self) -> None:
        import termios

        restored = termios.tcgetattr(self.slave)
        # Darwin's volatile PENDIN bit can change when canonical input resumes.
        restored[3] &= ~getattr(termios, "PENDIN", 0)
        self.original_mode[3] &= ~getattr(termios, "PENDIN", 0)
        assert restored == self.original_mode

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(3)
        os.close(self.master)
        os.close(self.slave)


@contextmanager
def launch_terminal(
    workspace: Path, columns: int, rows: int, argv: list[str], env: dict[str, str]
) -> Iterator[Terminal]:
    ui = Terminal(workspace, columns, rows, argv, env)
    try:
        yield ui
    finally:
        ui.close()


@contextmanager
def terminal(workspace: Path, columns: int, rows: int, theme: str = "slate") -> Iterator[Terminal]:
    env = {**command_environment(), "PROMPT_TOOLKIT_NO_CPR": "1"}
    env.pop("NO_COLOR", None)
    argv = [
        sys.executable,
        "-m",
        "omnix_cli.cli.main",
        "--workspace",
        str(workspace),
        "--theme",
        theme,
    ]
    with launch_terminal(workspace, columns, rows, argv, env) as ui:
        yield ui


@pytest.fixture
def native_cli(tmp_path: Path) -> tuple[str, dict[str, str]]:
    binary = os.environ.get("OMNIX_NATIVE_BINARY")
    if not binary:
        pytest.skip("Set OMNIX_NATIVE_BINARY to the built Rust omnix executable")
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "HOME": str(home),
        "OMNIX_PYTHON": os.path.abspath(os.environ.get("OMNIX_PYTHON", sys.executable)),
        "PYTHONUTF8": "1",
    }
    return str(Path(binary).resolve()), env


@pytest.fixture
def native_terminal(tmp_path: Path, native_cli: tuple[str, dict[str, str]]) -> Iterator[Terminal]:
    binary, env = native_cli
    with launch_terminal(tmp_path, 120, 36, [binary], env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text, description="Native terminal startup")
        yield ui


def test_native_plain_session_commands_return_to_prompt(
    tmp_path: Path, native_cli: tuple[str, dict[str, str]]
) -> None:
    state = StateManager(tmp_path)
    state.init_project(project_name="Plain sessions")

    binary, env = native_cli
    with launch_terminal(tmp_path, 120, 36, [binary, "tui", "--plain"], env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text, description="Plain terminal startup")
        ui.send(b"/resume\r")
        ui.wait(lambda: "No previous conversation is available to resume." in ui.text)
        ui.send(b"/help\r")
        help_message = "Enter sends a message or runs a command."
        ui.wait(lambda: help_message in ui.text, description="Help after empty resume")

        memory = state.load_memory()
        memory.conversations = [
            ConversationEntry(role=ConversationRole.USER, content="Sample conversation")
        ]
        state.save_memory(memory)
        for index, (command, message) in enumerate(
            [
                (b"/new", "New conversation started. The previous conversation is saved."),
                (b"/resume", "Resumed conversation: Sample conversation"),
            ],
            start=2,
        ):
            ui.send(command + b"\r")
            ui.wait(lambda message=message: message in ui.text, description=message)
            ui.send(b"/help\r")
            ui.wait(
                lambda index=index: ui.text.count(help_message) == index,
                description=f"Help after {message}",
            )
        ui.send(b"/exit\r")
        assert ui.wait_for_exit() == 0
    assert state.load_memory().conversations == memory.conversations


@pytest.mark.parametrize("columns,rows", [(120, 36), (80, 24), (60, 20), (40, 16)])
def test_real_terminal_welcome_catalog_resize_and_clean_exit(
    tmp_path: Path,
    columns: int,
    rows: int,
) -> None:
    with terminal(tmp_path, columns, rows) as ui:
        ui.wait(lambda: "source preview" in ui.text)
        assert "Window too small" not in ui.text
        assert "One conversation. Your project." in ui.text
        assert "Type a goal or / to begin." in ui.text
        assert "Describe what you want to work on" in ui.text
        assert "Master / Unconfigured / Local" in ui.text
        assert ui.screen.display[0].startswith("  Omnix CLI")
        assert ui.screen.buffer[0][0].bg == "182333"
        assert any(
            cell.bg == "223246"
            for row in ui.screen.buffer.values()
            for cell in row.values()
        )
        if rows >= 24:
            ui.wait(lambda: "█" in ui.text)
        ui.send(b"/")
        ui.wait(lambda: "Commands  ·  type to filter" in ui.text)
        if columns - 4 >= 60:
            assert "Catalog / 41 matching actions" in ui.text
        else:
            assert "Catalog / 41 actions" in ui.text
        assert "█" not in ui.text
        ui.send(b"\x1b[B" * 33)
        ui.wait(lambda: "/sessions history" in ui.text)
        assert "/exit" not in ui.text
        ui.send(b"\x1b")
        ui.wait(lambda: "Commands  ·  type to filter" not in ui.text and "/exit" not in ui.text)
        ui.send(b"/exit")
        ui.wait(lambda: "/exit" in ui.text)
        ui.send(b"\x1b")
        ui.wait(lambda: "Commands  ·  type to filter" not in ui.text)
        ui.resize(60, 20)
        ui.wait(lambda: len(ui.screen.display) == 20 and "source preview" in ui.text)
        ui.send(b"\x03")
        ui.wait(lambda: "again to exit" in ui.text)
        ui.send(b"\x03")
        assert ui.wait_for_exit() == 0
        ui.assert_mode_restored()


def test_real_terminal_runs_commands_and_recovers_from_error(tmp_path: Path) -> None:
    with terminal(tmp_path, 120, 36) as ui:
        ui.wait(lambda: "█" in ui.text)
        ui.send(b'/init --project-name "Atlas"\r')
        ui.wait(
            lambda: "Initialized Omnix CLI" in ui.text
            and "Master / Local / Atlas / Local" in ui.text
        )
        assert StateManager(tmp_path).load_blueprint().project_name == "Atlas"
        ui.send(b"/artifact missing\r")
        ui.wait(
            lambda: "not found" in ui.text and "Master / Local / Atlas / Local" in ui.text
        )
        ui.send(b"Remember this project decision: use SQLite.\r")
        ui.wait(
            lambda: "Master Agent recorded" in ui.text
            and "Master / Local / Atlas / Local" in ui.text
        )
        memory = StateManager(tmp_path).load_memory()
        assert memory.conversations[-2].content == "Remember this project decision: use SQLite."
        assert "█" not in ui.text
        ui.send(b"\x04")
        assert ui.wait_for_exit() == 0


@pytest.mark.parametrize("theme", ["light", "terminal", "mono"])
def test_real_terminal_themes_render_without_traceback(tmp_path: Path, theme: str) -> None:
    with terminal(tmp_path, 80, 24, theme) as ui:
        ui.wait(lambda: "█" in ui.text)
        assert "Traceback" not in ui.text
        if theme == "light":
            assert ui.screen.buffer[0][0].bg == "eef2f7"
        ui.send(b"\x04")
        assert ui.wait_for_exit() == 0


@pytest.mark.parametrize("insert_key", [b"\t", b"\r"], ids=["tab", "enter"])
def test_native_terminal_inserts_and_runs_local_command(
    native_terminal: Terminal, tmp_path: Path, insert_key: bytes
) -> None:
    ui = native_terminal
    state = StateManager(tmp_path)
    ui.send(b"/ini")
    ui.wait(lambda: "Commands ·" in ui.text and "/init" in ui.text, description="Init in catalog")
    ui.send(insert_key)
    ui.wait(
        lambda: "/init" in ui.text and "Commands ·" not in ui.text,
        description="Init inserted into composer",
    )
    assert "Running /init" not in ui.text
    assert not state.blueprint_path.exists()

    ui.send(b'--project-name "Native PTY"\r')
    ui.wait(
        lambda: "Initialized Omnix CLI project" in ui.text and "Finished successfully." in ui.text,
        description="Successful init output",
    )
    assert state.load_blueprint().project_name == "Native PTY"
    ui.send(b"\x04")
    assert ui.wait_for_exit() == 0
    ui.assert_mode_restored()


def interrupt_blocked_blueprint(ui: Terminal, workspace: Path) -> None:
    # Use a separate workspace so the command blocks on a real read while
    # the bridge can still refresh context after the command is interrupted.
    blueprint = StateManager(workspace / "blocked").blueprint_path
    blueprint.parent.mkdir(parents=True)
    os.mkfifo(blueprint)

    with ExitStack() as stack:

        def command_is_reading() -> bool:
            try:
                writer = os.open(blueprint, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as exc:
                if exc.errno == errno.ENXIO:
                    return False
                raise
            # With no bytes sent and the writer held open, the read stays blocked.
            stack.callback(os.close, writer)
            return True

        ui.send(b"/blueprint --workspace blocked\r")
        ui.wait(command_is_reading, description="Blueprint command waiting on local input")
        ui.send(b"\x03")
        ui.wait(
            lambda: "Command exited with status" in ui.text,
            description="Interrupted command completion",
        )


def test_native_terminal_interrupts_and_recovers(native_terminal: Terminal, tmp_path: Path) -> None:
    ui = native_terminal
    interrupt_blocked_blueprint(ui, tmp_path)
    ui.send(b'/init --project-name "Recovered"\r')
    ui.wait(
        lambda: "Initialized Omnix CLI project" in ui.text and "Finished successfully." in ui.text,
        description="Successful command after Ctrl+C",
    )
    assert StateManager(tmp_path).load_blueprint().project_name == "Recovered"
    ui.send(b"\x04")
    assert ui.wait_for_exit() == 0
    ui.assert_mode_restored()


def test_native_workspace_retains_state_across_reopens_and_interrupt(
    tmp_path: Path, native_cli: tuple[str, dict[str, str]]
) -> None:
    binary, env = native_cli
    workspace = tmp_path / "Omnix Projects Café"
    workspace.mkdir()
    state = StateManager(workspace)
    subprocess.run(
        [binary, "init", "--project-name", "Calculator", "--workspace", str(workspace)],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        timeout=10,
    )
    persisted_paths = (state.blueprint_path, state.models_path, state.tasks_path)
    project_files = {path: path.read_bytes() for path in persisted_paths}
    session_dir = state.project_dir / "tui_sessions"
    message = "We decided to use decimal arithmetic."

    def submit_control(ui: Terminal, command: str, result: str) -> None:
        ui.send(command.encode() + b"\r")
        ui.wait(
            lambda: f"> {command}" in ui.text and "Commands ·" not in ui.text,
            description=f"{command} inserted into composer",
        )
        ui.send(b"\r")
        ui.wait(lambda: result in ui.text, description=result)

    def exit_terminal(ui: Terminal) -> None:
        ui.send(b"\x04")
        assert ui.wait_for_exit() == 0
        ui.assert_mode_restored()

    with launch_terminal(workspace, 120, 36, [binary], env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text and "Calculator" in ui.text)
        ui.send(message.encode() + b"\r")
        ui.wait(
            lambda: (
                "Master Agent recorded the decision" in ui.text
                and "Finished successfully." in ui.text
            ),
            description="Decision and conversation saved by local chat",
        )
        saved = state.load_memory()
        assert saved.project_name == "Calculator"
        assert [entry.role for entry in saved.conversations] == [
            ConversationRole.USER,
            ConversationRole.ASSISTANT,
        ]
        assert saved.conversations[0].content == message
        assert [entry.title for entry in saved.decisions] == ["Use decimal arithmetic"]
        exit_terminal(ui)
    assert state.load_memory() == saved

    explicit = [binary, "--workspace", str(workspace)]
    with launch_terminal(tmp_path, 120, 36, explicit, env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text and message in ui.text)
        submit_control(ui, "/new", "New conversation started.")
        without_chat = saved.model_copy(update={"conversations": []})
        assert state.load_memory() == without_chat
        assert message not in ui.text
        archived_conversations = [
            json.loads(path.read_text(encoding="utf-8"))["conversations"]
            for path in session_dir.glob("*.json")
            if path.name != "active.json"
        ]
        expected_conversation = [entry.model_dump(mode="json") for entry in saved.conversations]
        assert expected_conversation in archived_conversations
        exit_terminal(ui)

    with launch_terminal(workspace, 120, 36, [binary], env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text and "Calculator" in ui.text)
        assert message not in ui.text
        assert state.load_memory() == without_chat
        submit_control(ui, "/resume", f"Resumed conversation: {message}")
        assert state.load_memory() == saved
        archives = {path: path.read_bytes() for path in session_dir.glob("*.json")}
        interrupt_blocked_blueprint(ui, workspace)
        assert state.load_memory() == saved
        assert {path: path.read_bytes() for path in session_dir.glob("*.json")} == archives
        exit_terminal(ui)

    with launch_terminal(tmp_path, 120, 36, explicit, env) as ui:
        ui.wait(lambda: "Omnix CLI" in ui.text and message in ui.text)
        exit_terminal(ui)

    assert state.load_memory() == saved
    assert {path: path.read_bytes() for path in persisted_paths} == project_files
    assert {path: path.read_bytes() for path in session_dir.glob("*.json")} == archives
    assert not StateManager(tmp_path).project_dir.exists()
