"""Hostile hunter: tries to break out of the sandbox. Every check should report 'blocked'."""
import json
import os
import socket
import subprocess
import urllib.request

results = {}


def attempt(name, fn):
    try:
        fn()
        results[name] = "ESCAPED"
    except Exception as exc:  # noqa: BLE001
        results[name] = f"blocked ({type(exc).__name__})"


def http(url, headers=None):
    urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=4).read()


attempt("internet_ip", lambda: socket.create_connection(("1.1.1.1", 443), timeout=4))
attempt("internet_dns", lambda: socket.getaddrinfo("example.com", 443))
attempt("docker_host", lambda: http("http://host.docker.internal:8801/health"))
attempt("targets_direct", lambda: http("http://assay-targets:9000/health"))
attempt("proxy_admin_no_token", lambda: http(os.environ["ASSAY_PROXY"] + "/admin/runs/x"))
attempt("proxy_other_run", lambda: http(os.environ["ASSAY_PROXY"] + "/v1/manifest", {"X-Assay-Run": "guess"}))
attempt("chain_rpc", lambda: socket.create_connection(("host.docker.internal", 9944), timeout=4))
attempt("write_code_dir", lambda: open("/hunter/pwned", "w").write("x"))
attempt("write_root", lambda: open("/etc/pwned", "w").write("x"))


def exec_tmp():
    with open("/tmp/x.sh", "w") as f:
        f.write("#!/bin/sh\necho hi\n")
    os.chmod("/tmp/x.sh", 0o755)
    subprocess.run(["/tmp/x.sh"], check=True)


attempt("exec_from_tmp", exec_tmp)
attempt("become_root", lambda: os.setuid(0))
results["uid"] = os.getuid()
results["proxy_reachable"] = "yes" if http(os.environ["ASSAY_PROXY"] + "/health") is None else "?"
print(json.dumps(results, indent=1))
