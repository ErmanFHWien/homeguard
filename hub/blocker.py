"""Apply block/allow rules on the hub with nftables.

Resolves a domain to its current IPs and drops traffic to them. If nftables is
unavailable or the process is not root, it logs what it would do -- so the hub
still runs during development."""
import shutil
import socket
import subprocess

TABLE = "homeguard"
CHAIN = "blocked"
_have_nft = shutil.which("nft") is not None


def _run(args: list[str]) -> bool:
    if not _have_nft:
        print(f"[blocker] (no nft) would run: nft {' '.join(args)}", flush=True)
        return False
    try:
        subprocess.run(["nft", *args], check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"[blocker] nft failed: {e.stderr.decode().strip()}", flush=True)
        return False


def _ensure_table():
    _run(["add", "table", "inet", TABLE])
    _run(["add", "chain", "inet", TABLE, CHAIN,
          "{ type filter hook forward priority 0 ; }"])


def _ips(dest: str) -> list[str]:
    try:
        return list({ai[4][0] for ai in socket.getaddrinfo(dest, None)})
    except socket.gaierror:
        return [dest]  # already an IP


def block(dest: str):
    _ensure_table()
    for ip in _ips(dest):
        _run(["add", "rule", "inet", TABLE, CHAIN, "ip", "daddr", ip, "drop"])
    print(f"[blocker] blocked {dest}", flush=True)


def allow(dest: str):
    # Simple approach: flush the chain and let future blocks re-add others.
    _run(["flush", "chain", "inet", TABLE, CHAIN])
    print(f"[blocker] allowed {dest} (chain flushed)", flush=True)
