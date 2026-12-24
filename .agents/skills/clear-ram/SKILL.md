---
name: clear-ram
description: Free RAM on this Linux machine without asking questions. Stops dev servers, orphaned MCP servers and Docker Compose stacks that nothing is using, then drops the page cache through a pkexec password prompt. Use when the user types /clear-ram or says the machine is slow, swapping or using too much memory.
---

# Clear RAM

Ask no questions. Stop what is dangling and unused, drop the caches, then report.

## Steps

1. Dry run, and read the plan:
   `python3 ~/.agents/skills/clear-ram/clear_ram.py`
2. Check every STOP line against "Never stop" below. A STOP that breaks it is a
   bug in the script: leave that item running, stop the others by hand
   (`kill <pids>`, `docker stop <names>`, then the pkexec line below), and tell
   the user which rule the script got wrong.
3. Apply, with a 5-minute command timeout because pkexec waits for the password:
   `python3 ~/.agents/skills/clear-ram/clear_ram.py --apply`
   The polkit dialog opens on the user's screen. Tell them it is coming in the
   same message as the call.
4. Verify: freed ports no longer listen (`ss -ltn`), stopped containers are gone
   from `docker ps`.
5. Report, briefly:
   - before and after table: used, free, available, swap used, zram total
   - what stopped, each with its restart command from the plan
   - what was kept and why, only where it is big (over ~300 MB)
   - the biggest remaining consumers and what the user can do about them
     (Firefox: `about:unloads`, or `about:memory` then "Minimize memory usage";
     long-running Electron apps: restart them)
   - that dropped cache refills as files are read: the lasting gain is the
     swap and used memory, not "free"

## What the script stops

- **Dangling process trees:** a root reparented to `systemd --user` or init,
  with no terminal, running bash, node, npm, ruby, python, chromium or an MCP
  server, from a git checkout or an agent scratchpad, older than 30 minutes,
  with no outside connection to any port it listens on. This catches
  `nohup npm run dev &` from agent shell commands, QA stubs, scratchpad servers,
  and MCP servers whose agent session died. The whole tree goes: SIGTERM, then
  SIGKILL after 10 seconds.
- **Idle Compose stacks:** no terminal, editor or agent session (or anything
  under one) works inside the checkout, no kept dev server runs there, and
  nothing is connected to a published port. Background daemons that merely
  started there (`flyctl agent`) do not count. `docker stop`, so volumes and
  data stay.
- **Dangling one-off containers** (`docker compose run`): over an hour old, no
  `compose run` client attached, nothing connected.
- **Page cache:** `sync`, `drop_caches=3`, `compact_memory`, through `pkexec`.

## Never stop

- Live agent sessions (`claude`, `codex`, `agy`, `antigravity`) or anything under them, including their MCP servers
- Browsers, Slack, 1Password, Hyprland, terminals, editors, any desktop app
- Anything attached to a terminal
- Root-owned or system services, and containers not from Compose
- A dev tree younger than 30 minutes or with an open connection (an open
  browser tab keeps a Next.js HMR socket, so the tab counts as use)

## Do not

- Run `sudo` in a shell command: there is no tty for the password. Use `pkexec`.
- Run `swapoff`/`swapon` to "clear swap": with zram it decompresses every
  swapped page back into RAM and uses more memory, not less.
- Kill Firefox content processes: that crashes tabs. Point the user at
  `about:unloads`.
- `docker rm`, `docker system prune` or volume removal: stopping frees the RAM,
  removing only loses state.
