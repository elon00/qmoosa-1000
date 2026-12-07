"""Prepare and execute source repairs on exact, owned public GitHub snapshots.

This program does not push, merge, deploy, or hold cross-repository credentials.
Only after real validation does it emit a content-addressed proposed patch.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"
CACHE = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "qmoosa-validation-envs"
BLOBS: dict[str, str] = {}

GENERIC_HASHES = {
    "src/qmoosa_core/pqc.py": ("42ec08c93c720e587dd92640cd767add36f438a4", "generic_pqc.py"),
    "src/qmoosa_core/x402_bazaar.py": ("fbacd4d63d81a50535b888132831fc459fe34981", "generic_payments.py"),
    "src/qmoosa_core/raven_rsi.py": ("1ba5aa7a622cf1a3047d73fbbe279fda3953f368", "raven_rsi.py"),
    "src/qmoosa_core/rea_analysis.py": ("24900e19b5eddaed25c2aa82e838b3a5e8ca00c9", "rea_analysis.py"),
    "src/qmoosa_core/tokenomics_launchpad.py": ("808316f0c6c51cc54234e1a786fd8b14b1d3e5d7", "tokenomics.py"),
    "tests/test_reality_suite.py": ("ffd5139bb176b697c6f278b68a4a06db13755307", "generic_tests.py"),
    "src/qmoosa_core/quicknode_rpc.py": ("06ff85e00d55270fe86e96004d0750e4050f167c", "quicknode_rpc.py"),
    "src/qmoosa_core/agentic_chatbots.py": ("d1825465b25b91adbdcaf39c8bffc28bc1f5eb15", "agentic_chatbots.py"),
    "src/qmoosa_core/multiwallet_qr.py": ("6a38a35385f849f5a611d1b875f7fac97e047bba", "multiwallet_qr.py"),
}
SOVEREIGN_HASHES = {
    "src/pqc_layer.py": ("0430497bcdf9f8f94eb5604cf5e16b78246779bf", "sovereign_pqc.py"),
    "src/x402_telemetry.py": ("d06b6d93d1bfe0952316434ca001e8fde9817ad3", "sovereign_payments.py"),
}
DEPLOY_HASH = "2d18a3bea8c4ac88ce486a019c40d781054aa79f"


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def safe_env(root: Path | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if not any(word in key.upper() for word in ("TOKEN", "PASSWORD", "SECRET", "PRIVATE_KEY"))}
    env.update({"CI": "true", "QMOOSA_DEPLOY": "disabled", "PYTHONUTF8": "1"})
    env.pop("PYTHONPATH", None)
    return env


def run(args: list[str], cwd: Path, timeout: int = 180) -> dict:
    started = time.monotonic()
    try:
        result = subprocess.run(args, cwd=cwd, env=safe_env(cwd), capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=timeout)
        output, code = result.stdout + result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        output, code = f"Command exceeded {timeout}s", 124
    return {"command": args, "returncode": code, "elapsed_seconds": round(time.monotonic()-started, 3),
            "output_sha256": hashlib.sha256(output.encode()).hexdigest(), "tail": output[-5000:]}


def required(args: list[str], cwd: Path, timeout: int = 180) -> dict:
    result = run(args, cwd, timeout)
    if result["returncode"] != 0:
        raise RuntimeError(json.dumps(result))
    return result


def emit(kind: str, record: dict) -> None:
    print("QMOOSA_" + kind + " " + json.dumps(record, ensure_ascii=True, separators=(",", ":")), flush=True)


def source_matches(root: Path, table: dict) -> bool:
    return all((root / path).is_file() and blob_sha((root / path).read_bytes()) == expected
               for path, (expected, _) in table.items())


def patch_table(root: Path, table: dict) -> None:
    if not source_matches(root, table):
        raise ValueError("Shared source fingerprint changed; manual review required")
    for path, (_, template) in table.items():
        (root / path).write_bytes((TEMPLATES / (template + ".txt")).read_bytes())


def class_ast(source: str, name: str) -> str:
    nodes = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == name]
    if len(nodes) != 1:
        raise ValueError("Expected exactly one matching class")
    return ast.dump(nodes[0], include_attributes=False)


def apply_repairs(root: Path) -> str:
    if source_matches(root, GENERIC_HASHES):
        patch_table(root, GENERIC_HASHES)
        family = "generic"
    elif source_matches(root, SOVEREIGN_HASHES):
        core = root / "src/sovereign_core.py"
        reference = (HERE / "sovereign-reference.json").read_text(encoding="utf-8")
        if class_ast(core.read_text(encoding="utf-8"), "SovereignNode") != class_ast(json.loads(reference)["source"], "SovereignNode"):
            raise ValueError("Sovereign source is a different implementation; manual review required")
        tests = root / "tests/reality_check_test.py"
        if not tests.is_file():
            raise ValueError("Expected existing sovereign suite")
        patch_table(root, SOVEREIGN_HASHES)
        core.write_bytes((TEMPLATES / "sovereign_core.py.txt").read_bytes())
        tests.write_bytes((TEMPLATES / "sovereign_tests.py.txt").read_bytes())
        family = "sovereign"
    else:
        raise ValueError("Repository is outside the two reviewed source families")

    workflow_repairs = {
        ".github/workflows/global-readiness.yml": ("3e0b2ebab3fbcd862cf7846fea595632e9fcac16", "global_workflow.yml"),
        ".github/workflows/dapp-ci.yml": ("266c08b1312407c4d0b5715674341be5f4a97645", "dapp_workflow.yml"),
    }
    if family == "generic":
        workflow_repairs[".github/workflows/codeql_reality_gate.yml"] = ("0f02a5ed690bf1583251a818ccce6bd354e73a93", "generic_codeql.yml")
    else:
        workflow_repairs[".github/workflows/codeql-reality-check.yml"] = ("3ab4e60d0ea4184f2d15410a347232b857754c1e", "sovereign_codeql.yml")
    patch_table(root, workflow_repairs)
    configuration = root / "pytest.ini"
    if configuration.exists():
        raise ValueError("Existing pytest configuration requires review")
    configuration.write_bytes((TEMPLATES / "pytest.ini.txt").read_bytes())
    package_path = root / "package.json"
    if package_path.is_file():
        package = json.loads(package_path.read_text(encoding="utf-8"))
        scripts = package.setdefault("scripts", {})
        for key, command in list(scripts.items()):
            if isinstance(command, str) and any(marker in command for marker in ("unittest", "pytest", "test_reality_suite.py", "reality_check_harness.py")):
                scripts[key] = "python -m pytest -q"
        scripts["test:python"] = "python -m pytest -q"
        package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

    requirements = root / "requirements.txt"
    lines = requirements.read_text(encoding="utf-8-sig").splitlines()
    lines = [line for line in lines if not re.match(r"^\s*cryptography(?:\s|[<>=!~]|$)", line)]
    lines.append("cryptography==51.0.1")
    if family == "generic":
        lines.append("eth-utils==6.0.0")
        (root / "tests/test_rpc_qr_regressions.py").write_bytes((TEMPLATES / "rpc_qr_tests.py.txt").read_bytes())
        (root / "tests/test_tokenomics_edges.py").write_bytes((TEMPLATES / "tokenomics_edges.py.txt").read_bytes())
    requirements.write_text("\n".join(lines) + "\n", encoding="utf-8")
    deploy = root / ".github/workflows/testnet-mainnet-deploy.yml"
    if not deploy.is_file() or blob_sha(deploy.read_bytes()) != DEPLOY_HASH:
        raise ValueError("Deployment workflow differs; manual review required")
    deploy.write_bytes((TEMPLATES / "deploy_workflow.yml.txt").read_bytes())
    guard = root / "tools/require_release_evidence.py"
    guard.parent.mkdir(parents=True, exist_ok=True)
    guard.write_bytes((TEMPLATES / "release_guard.py.txt").read_bytes())
    readiness = {
        "status": "BLOCKED",
        "production_ready": False,
        "scope": "Cryptographic primitive and fail-closed source repairs; deployment is unimplemented",
        "blockers": [
            "No real payment settlement or finality verifier is configured",
            "No implemented deployment adapter or independently verified deployment evidence",
            "NIST known-answer vector coverage and independent security review remain outstanding",
            "Runtime integration, persistence and complete implementation correspondence require verification",
            "Existing generic Lean mint models have not been reconciled to the actual governedMint authorization, cooldown, recipient and supply-relative limit",
            "Solidity token annual-emission claims and absent Foundry configuration require separate remediation",
            "No live RPC-provider, model-provider or wallet-session evidence has been produced",
        ],
    }
    (root / "SECURITY_READINESS.json").write_text(json.dumps(readiness, indent=2) + "\n", encoding="utf-8")
    return family


def interpreter(root: Path) -> Path:
    specification = (root / "requirements.txt").read_text(encoding="utf-8")
    if any(marker in specification for marker in ("git+", "http://", "https://", "--", "file:")):
        raise ValueError("Nonstandard dependency sources need explicit review")
    identity = hashlib.sha256(specification.encode()).hexdigest()
    directory = CACHE / identity
    python = directory / "bin/python"
    marker = directory / ".ready"
    if not marker.is_file():
        directory.mkdir(parents=True, exist_ok=True)
        venv.EnvBuilder(with_pip=True, system_site_packages=True).create(directory)
        required([str(python), "-m", "pip", "install", "-r", str(root / "requirements.txt")], root, 240)
        required([str(python), "-m", "pip", "check"], root)
        marker.write_text(identity, encoding="ascii")
    return python


def repair_one(item: dict) -> dict:
    repo, sha = item["repo"], item["head_sha"]
    result = {"repo":repo, "pr":item["pr"], "head_sha":sha,
              "observed_run":os.environ.get("GITHUB_RUN_ID"), "production_ready":False, "version":4}
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return dict(result, status="BLOCKED_INVALID_MANIFEST")
    with tempfile.TemporaryDirectory(prefix="qmoosa-verify-") as temporary:
        root = Path(temporary) / "source"
        root.mkdir()
        try:
            required(["git", "init", "-q"], root)
            required(["git", "remote", "add", "origin", f"https://github.com/elon00/{repo}.git"], root)
            required(["git", "-c", "protocol.version=2", "fetch", "--depth=1", "origin", sha], root, 90)
            required(["git", "checkout", "--detach", "FETCH_HEAD"], root)
            exact = required(["git", "rev-parse", "HEAD"], root)["tail"].strip()
            if exact != sha:
                raise ValueError("Checkout did not match audited commit")
            # Inspect files using Git directly; never use a truncated log to define scope.
            paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode("utf-8").split("\0")
            if any((root / name).is_symlink() for name in paths if name):
                raise ValueError("Symlinked source requires manual handling")
            if any(Path(name).name == "AGENTS.md" for name in paths if name):
                raise ValueError("Repository instructions require manual handling")
            if any(Path(name).name == ".env" or ".secrets" in Path(name).parts for name in paths if name):
                raise ValueError("Sensitive files require a separate security review")
            for name in paths:
                path = root / name
                if name.endswith(".py") and "tests" in Path(name).parts and path.is_file():
                    source = path.read_text(encoding="utf-8-sig")
                    if re.search(r"\b(send_raw_transaction|send_transaction|broadcast_tx|sendTransaction|sendRawTransaction)\s*\(", source):
                        raise ValueError("Transaction-writing tests require explicit environment isolation")
            result["family"] = apply_repairs(root)
            python = interpreter(root)
            # Fix actual source; no lint rules or tests are skipped.
            for name in paths:
                path = root / name
                if name.endswith(".py") and path.is_file() and path.read_bytes().startswith(b"#!"):
                    path.chmod(path.stat().st_mode | 0o111)
            result["lint_fix"] = run(
                [sys.executable, "-m", "ruff", "check", ".", "--fix", "--extend-select", "I,UP,EXE", "--target-version", "py311"], root)
            result["lint"] = run(
                [sys.executable, "-m", "ruff", "check", ".", "--extend-select", "I,UP,EXE", "--target-version", "py311"], root)
            result["tests"] = run([str(python), "-m", "pytest", "-q", "--import-mode=importlib"], root, 180)
            result["dependency_consistency"] = run([str(python), "-m", "pip", "check"], root)
            result["python_version"] = run([str(python), "--version"], root)["tail"].strip()
            result["crypto_version"] = run([str(python), "-c", "import cryptography; print(cryptography.__version__)"], root)["tail"].strip()
            if any(result[key]["returncode"] != 0 for key in ("lint", "tests", "dependency_consistency")):
                result["status"] = "BLOCKED_VALIDATION_FAILURE"
                return result
            # Stage only to inspect an exact immutable proposed tree; no commit or push.
            required(["git", "add", "-u"], root)
            required(["git", "add", "--", "SECURITY_READINESS.json", "tools/require_release_evidence.py", "pytest.ini"], root)
            if result["family"] == "generic":
                required(["git", "add", "--", "tests/test_rpc_qr_regressions.py", "tests/test_tokenomics_edges.py"], root)
            changed = subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"], cwd=root).decode("utf-8").split("\0")
            entries = []
            for name in changed:
                if not name:
                    continue
                path = root / name
                data = path.read_bytes()
                content = data.decode("utf-8")
                digest = blob_sha(data)
                stage = subprocess.check_output(["git", "ls-files", "--stage", "--", name], cwd=root).decode("utf-8")
                mode = stage.split()[0]
                if mode not in ("100644", "100755"):
                    raise ValueError("Unsupported patch entry mode")
                if digest not in BLOBS:
                    BLOBS[digest] = content
                    emit("BLOB", {"sha":digest, "content":content})
                entries.append({"path":name, "mode":mode, "sha":digest})
            result["entries"] = entries
            result["patch_sha256"] = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
            result["status"] = "VALIDATED_PROPOSED_PATCH"
            return result
        except Exception as exc:
            result.update(status="BLOCKED_ERROR", error=str(exc)[:6000])
            return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shard", type=int, required=True)
    args = parser.parse_args()
    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    items = manifest["repositories"]
    size = manifest["shard_size"]
    batch = items[args.shard * size:(args.shard + 1) * size]
    results = []
    for item in batch:
        result = repair_one(item)
        emit("RESULT", result)
        results.append(result)
    output = Path("production-results")
    output.mkdir(exist_ok=True)
    (output / f"shard-{args.shard}.json").write_text(json.dumps({"results":results, "blobs":BLOBS}, indent=2), encoding="utf-8")
    failed = sum(result["status"] != "VALIDATED_PROPOSED_PATCH" for result in results)
    print(f"Validated patches: {len(results)-failed}/{len(results)}; production certification: not granted")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
