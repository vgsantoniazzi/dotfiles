#!/usr/bin/env python3
"""Free RAM: stop dangling dev processes and idle Docker Compose stacks, then
drop the kernel page cache.

Dry run by default, printing the plan. --apply stops what the plan marks STOP
and drops the cache through pkexec, which opens the polkit password dialog.

A process tree is dangling when its root was orphaned to systemd --user or
init, has no terminal, works in a git checkout or an agent scratchpad, is older
than the minimum age, and nothing outside it is connected to a port it listens
on. A Compose stack is idle when no terminal, editor or agent session works
inside its checkout, no kept dev server runs there, and nothing is connected to
its published ports. A one-off container (docker compose run) is dangling when
it is over an hour old, no compose run client is attached, and nothing is
connected to it.
"""

import argparse
import functools
import json
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

AGENT_SESSION_NAMES = {"claude", "codex", "agy", "antigravity"}
TERMINAL_EDITOR_NAMES = {
    "ghostty", "alacritty", "kitty", "foot", "wezterm-gui", "tmux",
    "tmux: server", "zellij", "sshd", "code", "zed", "nvim", "vim", "emacs",
}
ANCHOR_NAMES = AGENT_SESSION_NAMES | TERMINAL_EDITOR_NAMES
DEV_ROOT_NAMES = {
    "bash", "sh", "zsh", "dash", "fish", "node", "npm", "npx", "pnpm", "yarn",
    "bun", "deno", "ruby", "bundle", "python", "python3", "uv", "chromium",
    "chrome", "headless_shell", "chrome-devtools-mcp", "playwright-mcp",
}
WORKSPACE_MARKERS = (
    "/tmp/claude-", "/tmp/codex", "/tmp/agy", ".gemini/antigravity",
    "/node_modules/", "ms-playwright", "chrome-devtools-mcp",
)
PACKAGE_RUNNERS = {"npm", "pnpm", "yarn", "bun"}
ONE_OFF_MINIMUM_AGE_SECONDS = 60 * 60
CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
HOME = Path.home()
MY_UID = os.getuid()
DROP_CACHES = "sync; echo 3 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory"


@dataclass
class Process:
    pid: int
    ppid: int
    uid: int
    tty: int
    age_seconds: float
    comm: str
    argv: list
    cwd: str | None
    rss_kb: int
    swap_kb: int

    @property
    def name(self):
        return os.path.basename(self.argv[0].split(" ")[0])

    @property
    def command(self):
        return " ".join(self.argv)

    @property
    def memory_mb(self):
        return (self.rss_kb + self.swap_kb) / 1024

    def works_in(self, root):
        return self.cwd is not None and (self.cwd == str(root) or self.cwd.startswith(f"{root}/"))


@dataclass
class Container:
    name: str
    project: str | None
    root: Path | None
    one_off: bool
    age_seconds: float
    host_ports: set
    memory_mb: float


@dataclass
class Socket:
    local_port: int
    peer_port: int
    pids: set


@dataclass
class Decision:
    stop: bool
    label: str
    reason: str
    memory_mb: float
    restart: str = ""
    pids: list = field(default_factory=list)
    containers: list = field(default_factory=list)


def is_agent_session(process):
    if process.name not in AGENT_SESSION_NAMES and process.comm not in AGENT_SESSION_NAMES:
        return False
    # Exclude global background Codex app-server daemons, while keeping checkout-scoped sessions
    if process.name == "codex" and "app-server" in process.argv:
        return not ("daemon" in process.argv or "--managed-daemon" in process.argv)
    return True


def is_anchor_process(process):
    return (
        process.name in TERMINAL_EDITOR_NAMES
        or process.comm in TERMINAL_EDITOR_NAMES
        or is_agent_session(process)
    )


class ProcessTable:
    def __init__(self, processes):
        self.processes = processes
        self.children = {}
        for process in processes.values():
            self.children.setdefault(process.ppid, []).append(process.pid)
        self.orphan_parents = {1} | {
            process.pid for process in processes.values()
            if process.uid == MY_UID and process.name == "systemd" and "--user" in process.argv
        }

    def tree(self, root_pid):
        pids, pending = [], [root_pid]
        while pending:
            pid = pending.pop()
            pids.append(pid)
            pending.extend(self.children.get(pid, []))
        return [self.processes[pid] for pid in pids if pid in self.processes]

    def orphaned_dev_roots(self):
        return [
            process for process in self.processes.values()
            if process.uid == MY_UID
            and process.ppid in self.orphan_parents
            and process.tty == 0
            and process.name in DEV_ROOT_NAMES
        ]

    def is_anchored(self, process):
        pid = process.pid
        while pid in self.processes and pid not in self.orphan_parents:
            if is_anchor_process(self.processes[pid]):
                return True
            pid = self.processes[pid].ppid
        return False

    def agent_sessions(self):
        return [
            process for process in self.processes.values()
            if is_agent_session(process)
        ]

    def this_session(self):
        pid = os.getpid()
        while pid in self.processes and pid not in self.orphan_parents:
            if is_agent_session(self.processes[pid]):
                return pid
            pid = self.processes[pid].ppid
        return None


class Network:
    def __init__(self):
        self.listening = {}
        self.established = []
        for line in run(["ss", "-tanpH"]).splitlines():
            self.record(line)

    def record(self, line):
        columns = line.split()
        if len(columns) < 5:
            return
        pids = {int(pid) for pid in re.findall(r"pid=(\d+)", line)}
        local_port, peer_port = port_of(columns[3]), port_of(columns[4])
        if columns[0] == "LISTEN":
            for pid in pids:
                self.listening.setdefault(pid, set()).add(local_port)
        elif columns[0] == "ESTAB":
            self.established.append(Socket(local_port, peer_port, pids))

    def ports_of(self, pids):
        return set().union(*(self.listening.get(pid, set()) for pid in pids))

    def outside_connections(self, ports, owner_pids):
        count = 0
        for socket in self.established:
            if socket.peer_port in ports:
                internal = bool(socket.pids) and socket.pids <= owner_pids
                count += 0 if internal else 1
            elif socket.local_port in ports and not self.has_host_client(socket):
                count += 1
        return count

    def has_host_client(self, server):
        return any(
            socket.local_port == server.peer_port and socket.peer_port == server.local_port
            for socket in self.established
        )


def run(command):
    try:
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ""


def port_of(address):
    port = address.rsplit(":", 1)[-1]
    return int(port) if port.isdigit() else 0


def kilobytes(value):
    return int(value.split()[0]) if value else 0


@functools.cache
def checkout_root(path):
    directory = Path(path)
    while directory != directory.parent and directory != HOME:
        if (directory / ".git").exists():
            return directory
        directory = directory.parent
    return None


def short_path(path):
    return str(path).replace(str(HOME), "~", 1) if path else "?"


def human_size(megabytes):
    return f"{megabytes / 1024:.1f} GB" if megabytes >= 1024 else f"{megabytes:.0f} MB"


def human_age(seconds):
    return f"{seconds / 3600:.1f}h" if seconds >= 3600 else f"{seconds / 60:.0f}m"


def read_processes():
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    processes = {}
    for directory in Path("/proc").iterdir():
        process = read_process(directory, uptime) if directory.name.isdigit() else None
        if process:
            processes[process.pid] = process
    return processes


def read_process(directory, uptime):
    try:
        stat = (directory / "stat").read_text()
        status = dict(line.split(":", 1) for line in (directory / "status").read_text().splitlines() if ":" in line)
        argv = [argument for argument in (directory / "cmdline").read_bytes().decode(errors="replace").split("\0") if argument]
    except OSError:
        return None
    if not argv:
        return None
    fields = stat[stat.rindex(")") + 2:].split()
    return Process(
        pid=int(directory.name),
        ppid=int(fields[1]),
        uid=int(status["Uid"].split()[0]),
        tty=int(fields[4]),
        age_seconds=uptime - int(fields[19]) / CLOCK_TICKS,
        comm=stat[stat.index("(") + 1:stat.rindex(")")],
        argv=argv,
        cwd=read_cwd(directory),
        rss_kb=kilobytes(status.get("VmRSS")),
        swap_kb=kilobytes(status.get("VmSwap")),
    )


def read_cwd(directory):
    try:
        return os.readlink(directory / "cwd")
    except OSError:
        return None


def in_workspace(process):
    if any(marker in f"{process.command} {process.cwd}" for marker in WORKSPACE_MARKERS):
        return True
    return process.cwd is not None and checkout_root(process.cwd) is not None


def dev_tree_decisions(table, network, minimum_age_seconds):
    decisions = []
    for root in table.orphaned_dev_roots():
        tree = table.tree(root.pid)
        if any(in_workspace(process) for process in tree):
            decisions.append(decide_dev_tree(root, tree, network, minimum_age_seconds))
    return decisions


def decide_dev_tree(root, tree, network, minimum_age_seconds):
    pids = {process.pid for process in tree}
    ports = network.ports_of(pids)
    connections = network.outside_connections(ports, pids)
    if any(is_anchor_process(process) for process in tree):
        stop, reason = False, "runs a terminal, editor or agent session"
    elif root.age_seconds < minimum_age_seconds:
        stop, reason = False, f"started {human_age(root.age_seconds)} ago"
    elif connections:
        stop, reason = False, f"{connections} open connection(s) on {ports_text(ports)}"
    else:
        stop, reason = True, f"orphaned, running {human_age(root.age_seconds)}, nothing connected"
    return Decision(
        stop=stop,
        label=tree_label(tree, ports),
        reason=reason,
        memory_mb=sum(process.memory_mb for process in tree),
        restart=restart_command(tree),
        pids=sorted(pids),
    )


def tree_label(tree, ports):
    largest = max(tree, key=lambda process: process.memory_mb)
    return f"{largest.command[:90]} · {short_path(largest.cwd)} · {ports_text(ports)}"


def ports_text(ports):
    return ", ".join(f":{port}" for port in sorted(ports)) or "no ports"


def restart_command(tree):
    runner = next((process for process in tree if process.name in PACKAGE_RUNNERS), None)
    if runner is None:
        return ""
    words = runner.command.split()
    if words[1:2] == ["run"] and len(words) > 3 and "--" not in words:
        words = words[:3] + ["--"] + words[3:]
    return f"cd {short_path(runner.cwd)} && {' '.join(words)}"


def read_containers():
    identifiers = run(["docker", "ps", "-q", "--no-trunc"]).split()
    if not identifiers:
        return []
    return [build_container(item) for item in json.loads(run(["docker", "inspect", *identifiers]) or "[]")]


def build_container(item):
    labels = item["Config"].get("Labels") or {}
    working_dir = labels.get("com.docker.compose.project.working_dir")
    started = datetime.fromisoformat(item["State"]["StartedAt"][:19]).replace(tzinfo=timezone.utc)
    return Container(
        name=item["Name"].lstrip("/"),
        project=labels.get("com.docker.compose.project"),
        root=(checkout_root(working_dir) or Path(working_dir)) if working_dir else None,
        one_off=labels.get("com.docker.compose.oneoff") == "True",
        age_seconds=(datetime.now(timezone.utc) - started).total_seconds(),
        host_ports=published_ports(item),
        memory_mb=container_memory_mb(item["Id"]),
    )


def published_ports(item):
    bindings = (item["NetworkSettings"].get("Ports") or {}).values()
    return {int(binding["HostPort"]) for group in bindings for binding in (group or []) if binding.get("HostPort")}


def container_memory_mb(identifier):
    scope = Path(f"/sys/fs/cgroup/system.slice/docker-{identifier}.scope")
    total = 0
    for counter in ("memory.current", "memory.swap.current"):
        try:
            total += int((scope / counter).read_text())
        except (OSError, ValueError):
            pass
    return total / 1048576


def container_decisions(containers, table, network, dev_decisions):
    kept_pids = {pid for decision in dev_decisions if not decision.stop for pid in decision.pids}
    holders = [
        process for process in table.processes.values()
        if process.uid == MY_UID and process.cwd
        and (process.pid in kept_pids or table.is_anchored(process))
    ]
    decisions = [
        Decision(False, container.name, "not from Docker Compose", container.memory_mb)
        for container in containers if container.project is None
    ]
    for project in sorted({container.project for container in containers if container.project}):
        members = [container for container in containers if container.project == project]
        decisions.extend(project_decisions(project, members, holders, network))
    return decisions


def project_decisions(project, members, holders, network):
    root = members[0].root
    workers = [process for process in holders if root and process.works_in(root)]
    services = [container for container in members if not container.one_off]
    decisions = [decide_one_off(container, workers, network) for container in members if container.one_off]
    if services:
        decisions.append(decide_stack(project, root, services, workers, network))
    return decisions


def decide_stack(project, root, services, workers, network):
    ports = set().union(*(container.host_ports for container in services))
    connections = network.outside_connections(ports, set())
    if workers:
        stop, reason = False, f"in use: {', '.join(sorted({process.name for process in workers}))} open in {short_path(root)}"
    elif connections:
        stop, reason = False, f"{connections} open connection(s) on {ports_text(ports)}"
    else:
        stop, reason = True, f"nothing open in {short_path(root)}, nothing connected"
    names = [container.name for container in services]
    return Decision(
        stop=stop,
        label=f"{project} stack ({len(names)} containers)",
        reason=reason,
        memory_mb=sum(container.memory_mb for container in services),
        restart=f"docker start {' '.join(names)}",
        containers=names,
    )


def decide_one_off(container, workers, network):
    attached = any("compose" in process.argv and "run" in process.argv for process in workers)
    connections = network.outside_connections(container.host_ports, set())
    if container.age_seconds < ONE_OFF_MINIMUM_AGE_SECONDS:
        stop, reason = False, f"one-off started {human_age(container.age_seconds)} ago"
    elif attached:
        stop, reason = False, "a docker compose run client is attached"
    elif connections:
        stop, reason = False, f"{connections} open connection(s) on {ports_text(container.host_ports)}"
    else:
        stop, reason = True, f"one-off running {human_age(container.age_seconds)}, detached, nothing connected"
    return Decision(stop, f"{container.name} (one-off)", reason, container.memory_mb, containers=[container.name])


def print_memory(title):
    print(f"\n== {title}")
    print(run(["free", "-h"]).rstrip())
    print(run(["zramctl"]).rstrip())


def print_plan(decisions):
    print("\n== Plan")
    if not decisions:
        print("Nothing dangling found.")
    for decision in sorted(decisions, key=lambda decision: (not decision.stop, -decision.memory_mb)):
        action = "STOP" if decision.stop else "KEEP"
        print(f"{action}  {human_size(decision.memory_mb):>7}  {decision.label}")
        print(f"               {decision.reason}")
        if decision.stop and decision.restart:
            print(f"               restart: {decision.restart}")
    freed = sum(decision.memory_mb for decision in decisions if decision.stop)
    print(f"\nRAM and swap held by STOP items: {human_size(freed)}")


def print_agent_sessions(table):
    current = table.this_session()
    print("\n== Active agent sessions (never stopped)")
    for session in sorted(table.agent_sessions(), key=lambda process: process.age_seconds):
        memory = sum(process.memory_mb for process in table.tree(session.pid))
        marker = " (this session)" if session.pid == current else ""
        print(f"pid {session.pid}  {session.name:8s}  {human_age(session.age_seconds):>6}  {human_size(memory):>7}  {short_path(session.cwd)}{marker}")


def print_top_consumers(table):
    totals = {}
    for process in table.processes.values():
        totals[process.name] = totals.get(process.name, 0) + process.memory_mb
    print("\n== Biggest consumers by program (RSS + swap, shared pages counted per process)")
    for name, megabytes in sorted(totals.items(), key=lambda item: -item[1])[:8]:
        print(f"{human_size(megabytes):>8}  {name}")


def stop_processes(pids):
    signal_all(pids, signal.SIGTERM)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and any(alive(pid) for pid in pids):
        time.sleep(0.5)
    survivors = [pid for pid in pids if alive(pid)]
    signal_all(survivors, signal.SIGKILL)
    print(f"Stopped {len(pids)} processes ({len(survivors)} needed SIGKILL).")


def signal_all(pids, signal_number):
    for pid in pids:
        try:
            os.kill(pid, signal_number)
        except (ProcessLookupError, PermissionError):
            pass


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def stop_containers(names):
    result = subprocess.run(["docker", "stop", *names], capture_output=True, text=True)
    print(f"Stopped containers: {result.stdout.split()}{' ' + result.stderr.strip() if result.returncode else ''}")


def drop_caches():
    if shutil.which("pkexec") is None:
        print("Cache not dropped: pkexec is not installed.")
        return
    result = subprocess.run(["pkexec", "sh", "-c", DROP_CACHES])
    print("Page cache dropped." if result.returncode == 0 else f"Cache not dropped: pkexec exited {result.returncode} (dismissed or denied).")


def apply_plan(decisions, keep_caches):
    print("\n== Applying")
    pids = [pid for decision in decisions if decision.stop for pid in decision.pids]
    names = [name for decision in decisions if decision.stop for name in decision.containers]
    if pids:
        stop_processes(pids)
    if names:
        stop_containers(names)
    if not keep_caches:
        drop_caches()


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="stop the STOP items and drop the page cache")
    parser.add_argument("--keep-caches", action="store_true", help="with --apply, skip dropping the page cache")
    parser.add_argument("--minimum-age-minutes", type=float, default=30, help="spare dev trees younger than this (default 30)")
    return parser.parse_args()


def main():
    arguments = parse_arguments()
    print_memory("Memory before")
    table = ProcessTable(read_processes())
    network = Network()
    decisions = dev_tree_decisions(table, network, arguments.minimum_age_minutes * 60)
    decisions += container_decisions(read_containers(), table, network, decisions)
    print_plan(decisions)
    print_agent_sessions(table)
    if not arguments.apply:
        print_top_consumers(table)
        print("\nDry run. Pass --apply to stop the STOP items and drop the page cache.")
        return
    apply_plan(decisions, arguments.keep_caches)
    time.sleep(1)
    print_memory("Memory after")
    print_top_consumers(ProcessTable(read_processes()))


if __name__ == "__main__":
    main()
