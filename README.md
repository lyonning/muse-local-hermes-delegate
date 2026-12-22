# Muse → Local Hermes Delegate

Let a cloud agent (built and verified with [Muse](https://muse.ai))
directly delegate tasks to a [Hermes Agent](https://hermesagent.com) running
on your own PC, over a private [Tailscale](https://tailscale.com) tailnet.

Instead of copying prompts into a local chat window and screenshotting the
results back, the cloud agent dispatches a work order, Hermes executes it
locally with its full toolset (terminal, files, skills), and the report comes
back as API output that the cloud agent reviews against evidence.

## How it works

```
Cloud agent (Muse)
  │  HTTPS, bearer key, only inside the tailnet
  ▼
<pc>.<tailnet>.ts.net        ← tailscale serve (tailnet-only, real cert)
  │  proxy
  ▼
127.0.0.1:8642               ← Hermes API Server (loopback only)
  ▼
Hermes Agent on your PC
```

Hermes ships an OpenAI-compatible API Server that stays bound to loopback.
`tailscale serve` is the only door, and it opens only inside your tailnet,
with a publicly trusted certificate — which is what allows a cloud agent's
credential vault to attach the API key safely.

## Quick start

1. Install Tailscale on the PC running Hermes; join the cloud agent (and
   optionally your phone) to the same tailnet.
2. On the PC, enable the Hermes API Server in its `.env`
   (`API_SERVER_ENABLED=true` plus a locally generated 64-hex-char
   `API_SERVER_KEY`), restart the gateway, and check
   `http://127.0.0.1:8642/health`.
3. Expose it tailnet-only: `tailscale serve --bg 8642`.
4. Store the key in the cloud agent's credential vault (bearer header, host
   `<pc>.<tailnet>.ts.net`), entered through its secure page — never in chat.
5. Verify and dispatch:

```bash
export HERMES_HOST="<pc>.<tailnet>.ts.net"
python3 scripts/hermes.py health
python3 scripts/hermes.py models
echo "Reply with exactly: OK. Do not call any tools." | python3 scripts/hermes.py chat
```

Full step-by-step setup, dispatch rules, and troubleshooting live in
[SKILL.md](SKILL.md), which doubles as an agent skill: point your agent at it
and it can run the whole flow.

## Security

- The Hermes API carries full local tool access, including terminal
  execution. Keep it tailnet-only: no `tailscale funnel`, no port
  forwarding, no public tunnel, no `0.0.0.0` binding.
- The key lives in exactly two places: the PC's Hermes `.env` and the cloud
  agent's credential vault. Never in chat, repos, logs, or command lines.
- Dispatch only inside the scope the user authorized; irreversible or
  outward actions need explicit confirmation first.
- Cut access anytime by removing the `API_SERVER_*` lines and restarting the
  gateway, or by removing the cloud agent's device from the tailnet.

## Requirements

- Hermes Agent with the API Server available (verified on v1.0.8, Windows
  native; the same flow applies on macOS/Linux with `~/.hermes/.env`)
- A Tailscale tailnet shared by the PC and the calling agent
- Python 3 for `scripts/hermes.py` (standard library only)

## License

MIT
