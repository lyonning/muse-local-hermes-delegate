#!/usr/bin/env python3
"""Call a local Hermes Agent API Server over a Tailscale tailnet.

Hermes listens on 127.0.0.1:8642 on the user's PC and is exposed
tailnet-only as HTTPS by `tailscale serve`. This helper talks to that
HTTPS address.

Configuration (environment):
  HERMES_HOST        required, e.g. my-pc.tail1234.ts.net
  HERMES_API_KEY     bearer key, for plain callers
  HERMES_CREDENTIAL  Muse custom-connector id (e.g. custom.hermes-local);
                     when set, the key is attached through Muse's credential
                     vault surrogate instead of HERMES_API_KEY, and requests
                     go through the Muse Tailscale proxy automatically
  HERMES_PROXY       optional explicit proxy URL for reaching the tailnet

The real key never belongs in this file, a repo, or a command argument.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def build_opener():
    proxy = os.environ.get("HERMES_PROXY")
    if not proxy and os.environ.get("HERMES_CREDENTIAL") and os.environ.get("HTTPS_PROXY"):
        # Muse: the Tailscale tunnel lives on the runtime proxy, port 3130.
        proxy = os.environ["HTTPS_PROXY"].rsplit(":", 1)[0] + ":3130"
    handlers = [NoRedirect()]
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"https": proxy}))
    return urllib.request.build_opener(*handlers)


def attach_auth(request, host):
    credential = os.environ.get("HERMES_CREDENTIAL")
    if credential:
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request

        add_surrogate_to_request(request, credential, allowed_hosts=[host])
        return
    key = os.environ.get("HERMES_API_KEY")
    if not key:
        print("set HERMES_API_KEY or HERMES_CREDENTIAL", file=sys.stderr)
        raise SystemExit(2)
    request.add_header("Authorization", f"Bearer {key}")


def call(host, path, payload=None, auth=True, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"https://{host}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    if auth:
        attach_auth(request, host)
    try:
        with build_opener().open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        print(f"HTTP {exc.code}: {body}", file=sys.stderr)
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("HERMES_HOST"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health", help="unauthenticated health check")
    sub.add_parser("models", help="list models (authenticated read)")
    chat = sub.add_parser("chat", help="send one task prompt read from stdin")
    chat.add_argument("--model", default="hermes-agent")
    chat.add_argument("--timeout", type=int, default=600)
    chat.add_argument("--json", action="store_true", help="print raw JSON response")
    args = parser.parse_args()

    if not args.host:
        print("set HERMES_HOST or pass --host", file=sys.stderr)
        raise SystemExit(2)

    if args.command == "health":
        print(json.dumps(call(args.host, "/health", auth=False), ensure_ascii=False))
    elif args.command == "models":
        print(json.dumps(call(args.host, "/v1/models"), ensure_ascii=False))
    elif args.command == "chat":
        prompt = sys.stdin.read().strip()
        if not prompt:
            print("empty prompt on stdin", file=sys.stderr)
            raise SystemExit(2)
        result = call(
            args.host,
            "/v1/chat/completions",
            payload={
                "model": args.model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
            },
            timeout=args.timeout,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(result["choices"][0]["message"]["content"])


if __name__ == "__main__":
    main()
