---
name: muse-local-hermes-delegate
description: Let a cloud agent (e.g. Muse) directly delegate tasks to a local Hermes Agent on the user's own PC over a Tailscale tailnet — setup, health checks, task dispatch, evidence-based review, and security boundaries. Use when a task must run on the user's local machine, local repos, or local-only tools through Hermes.
---

# Muse → Local Hermes Delegate

Delegate work from a cloud agent to a [Hermes Agent](https://hermesagent.com)
running on the user's own computer, over a private
[Tailscale](https://tailscale.com) tailnet. No public exposure, no pasting
prompts into a local chat window, no screenshots back and forth.

Verified end to end on 2026-12-22: cloud agent → tailnet HTTPS → Hermes API
Server on Windows; health check, model list, and a test task all passed, and
real tasks (file writes with SHA256 verification, git pull with HEAD/status
evidence) completed through this route.

## Architecture

```
Cloud agent (Muse)
  │  HTTPS, bearer key, only inside the tailnet
  ▼
<pc>.<tailnet>.ts.net        ← tailscale serve (tailnet-only, real cert)
  │  proxy
  ▼
127.0.0.1:8642               ← Hermes API Server (loopback only)
  ▼
Hermes Agent on the user's PC (full local tools: terminal, files, skills)
```

Key idea: Hermes already ships an OpenAI-compatible API Server. It stays bound
to loopback; `tailscale serve` is the only door, and it only opens inside the
tailnet with a publicly trusted certificate. That certificate is what lets a
cloud agent's credential vault attach the API key to requests safely.

## One-time setup

### 1. Put every device on one tailnet

- Install Tailscale on the PC that runs Hermes and log in.
- Join the cloud agent to the same tailnet. With Muse, its built-in
  Tailscale client prints an approval link; the user approves the device.
- Optional: add the user's phone the same way. Note that Android allows only
  one VPN at a time, so Tailscale and another VPN app must take turns.

### 2. Enable the Hermes API Server (on the PC)

Hermes reads secrets from its home `.env`
(`%LOCALAPPDATA%\hermes\.env` on native Windows, `~/.hermes/.env` elsewhere).
Generate a strong key locally and append two lines. Never send the key
through chat, and check first that no `API_SERVER_*` lines already exist.

```powershell
$envFile = "$env:LOCALAPPDATA\hermes\.env"
if ((Test-Path $envFile) -and (Select-String -Path $envFile -Pattern '^API_SERVER_(ENABLED|KEY)=' -Quiet)) {
  Write-Host 'STOP: API_SERVER already configured'
} else {
  if (Test-Path $envFile) { Copy-Item $envFile "$envFile.bak" -Force }
  $bytes = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $key = -join ($bytes | ForEach-Object { $_.ToString('x2') })
  Add-Content -Path $envFile -Encoding ascii -Value "`nAPI_SERVER_ENABLED=true`nAPI_SERVER_KEY=$key"
  Write-Host 'Save this key in your password manager. Do not paste it in chat:'
  Write-Host $key
}
```

Do not set `API_SERVER_HOST`. Loopback-only is the point.

Restart and verify locally:

```powershell
hermes gateway restart
hermes gateway status
curl.exe -s http://127.0.0.1:8642/health
# {"status": "ok", "platform": "hermes-agent", "version": "..."}
```

### 3. Expose it to the tailnet only (on the PC)

```powershell
tailscale serve --bg 8642
tailscale serve status
# https://<pc>.<tailnet>.ts.net (tailnet only)
# |-- / proxy http://127.0.0.1:8642
```

`--bg` persists across reboots. Never use `tailscale funnel`, port
forwarding, or a public tunnel for this: the API carries Hermes' full tool
access, including terminal commands on the PC.

### 4. Store the key in the cloud agent's credential vault

Register a custom API connector for host `<pc>.<tailnet>.ts.net` with
`api_key` auth and `bearer_header` placement, and have the user enter the key
through the secure entry page. The agent never sees the raw key; the vault
attaches it only to HTTPS requests to that exact host.

For non-Muse callers, keep the key in an environment variable on the calling
machine (`HERMES_API_KEY`), never in a repo or command argument.

### 5. Verify from the cloud side

```bash
export HERMES_HOST="<pc>.<tailnet>.ts.net"
python3 scripts/hermes.py health   # unauthenticated, expect status ok
python3 scripts/hermes.py models   # authenticated, expect id "hermes-agent"
echo "Reply with exactly: OK. Do not call any tools." | python3 scripts/hermes.py chat
```

Muse callers also need requests routed through the Tailscale proxy and the
vault surrogate attached; `scripts/hermes.py` handles both when
`HERMES_CREDENTIAL` is set (see README).

## Dispatching tasks

- Probe first: `health`, then `models`. If either fails, stop and report.
  Usual causes: PC off or asleep, Tailscale disconnected, gateway stopped.
  Do not retry in a loop.
- Write the dispatch prompt like a work order: working directory, scope and
  off-limits areas, acceptance criteria, and the exact evidence to report
  back (changed files, command output, hashes, test results).
- Pass the prompt on stdin, never as a command argument.
- Long tasks: raise `--timeout` and run in the background. A timeout does not
  prove the task stopped on the PC; check state before re-sending the same
  task.
- Review the report against evidence, not conclusions. A delegate's root-cause
  claim must cite a test it actually ran, with output quoted; when its
  conclusion contradicts its own measurements, trust the measurements.
  (Learned the hard way: a delegated diagnosis once blamed correct config
  syntax while its own parse test showed zero errors; the real bug was a typo
  in a test script.)

## Security boundaries

- The API equals Hermes' full toolset, including terminal execution on the
  user's PC. Dispatch only inside the task scope the user authorized.
  Irreversible or outward actions (deleting files, installing software,
  sending messages, publishing) need the user's explicit confirmation first.
- Tailnet-only, always. No Funnel, no port mapping, no public tunnel, no
  binding the API Server to `0.0.0.0`.
- The key lives in exactly two places: the PC's Hermes `.env` and the cloud
  agent's credential vault. Never in chat, repos, logs, or command lines.
- Reachability requires the PC on, awake, signed in to Tailscale, with the
  Hermes gateway running. There is no offline queue.
- To cut access: remove the `API_SERVER_*` lines and restart the gateway, or
  remove the cloud agent's device from the tailnet.

## Troubleshooting

- Connection failure: PC off/asleep, Tailscale down, or gateway stopped.
  Check `hermes gateway status` and `tailscale serve status` on the PC.
- HTTP 401: stored key no longer matches `API_SERVER_KEY` in `.env`. Confirm
  the request actually carried the credential before rotating anything.
- On Windows, Hermes' bundled portable git can hang on the credential helper
  in non-interactive runs. For git tasks, name the system git explicitly,
  e.g. `C:\Program Files\Git\cmd\git`.
- New Hermes skills load per session. A freshly dispatched task is a new
  session and picks up skill updates immediately; already-open local
  sessions need `hermes gateway restart` or a new session.
