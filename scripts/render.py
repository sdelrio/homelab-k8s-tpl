#!/usr/bin/env python3
"""
scripts/render.py — Fleet Inventory Orchestrator
=================================================
Reads inventory/clusters.yaml, then for each cluster:

  1. Renders manifests using the configured engine (copier | ytt).
  2. Distributes the output based on the configured target:
       - target: git  → commits rendered manifests to branch deploy/<cluster-name>
       - target: oci  → packages and pushes a Flux-compatible OCI artifact

Per-cluster OCI registry override:
  Each cluster may define `oci_registry` to override the default push destination.
  If omitted, the default is derived from the GITHUB_REPOSITORY env-var:
      ghcr.io/<GITHUB_REPOSITORY>/manifests

Usage:
  python3 scripts/render.py [options]

Options:
  --cluster NAME    Only process the cluster with this name (repeatable)
  --dry-run         Print what would happen without executing any commands
  --output-dir DIR  Override the base temp output directory (default: /tmp/gitops-render)
  --inventory FILE  Path to clusters.yaml (default: inventory/clusters.yaml)
  -v, --verbose     Enable verbose (DEBUG) logging
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml  # pip install pyyaml

# ── Constants ─────────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INVENTORY = REPO_ROOT / "inventory" / "clusters.yaml"
TEMPLATES_DIR = REPO_ROOT / "templates"
COPIER_TEMPLATE_DIR = TEMPLATES_DIR / "copier"
YTT_TEMPLATE_DIR = TEMPLATES_DIR / "ytt"

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stdout,
)
log = logging.getLogger("render")


# ── Helpers ───────────────────────────────────────────────────────────────────

def run(
    cmd: list[str],
    *,
    check: bool = True,
    capture: bool = False,
    dry_run: bool = False,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run a shell command, honouring --dry-run."""
    display = " ".join(cmd)
    if dry_run:
        log.info("[DRY-RUN] would run: %s", display)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    log.debug("$ %s", display)
    merged_env = {**os.environ, **(env or {})}
    result = subprocess.run(
        cmd,
        check=check,
        capture_output=capture,
        text=True,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
    )
    if result.stdout:
        log.debug("stdout: %s", result.stdout.strip())
    return result


def require_tool(name: str) -> None:
    """Exit early with a helpful message if a CLI tool is missing."""
    if shutil.which(name) is None:
        log.error(
            "Required tool '%s' not found in PATH. "
            "Check the README for installation instructions.",
            name,
        )
        sys.exit(1)


def default_oci_registry() -> str:
    """Derive the default OCI registry from the GitHub repository context."""
    github_repo = os.environ.get("GITHUB_REPOSITORY", "sdelrio/homelab-k8s-tpl")
    return f"ghcr.io/{github_repo}/manifests"


# ── Engine: Copier ────────────────────────────────────────────────────────────

def render_copier(cluster: dict[str, Any], output_dir: Path, dry_run: bool) -> None:
    """
    Run `copier copy` to render Jinja2 templates for the cluster.

    Copier is invoked in non-interactive mode (`--defaults`) and each variable
    from the cluster's `variables` block is passed as a `--data KEY=VALUE`
    argument so CI doesn't block waiting for user input.
    """
    require_tool("copier")

    variables: dict[str, Any] = cluster.get("variables", {})
    data_args: list[str] = []
    for key, value in variables.items():
        data_args += ["--data", f"{key}={value}"]

    cmd = [
        "copier", "copy",
        "--defaults",          # skip interactive prompts, use defaults/data values
        "--overwrite",         # overwrite existing files in output_dir
        "--quiet",             # suppress copier's own progress output
        str(COPIER_TEMPLATE_DIR),
        str(output_dir),
        *data_args,
    ]

    log.info("[copier] Rendering cluster '%s' → %s", cluster["name"], output_dir)
    run(cmd, dry_run=dry_run)


# ── Engine: ytt ───────────────────────────────────────────────────────────────

def render_ytt(cluster: dict[str, Any], output_dir: Path, dry_run: bool) -> None:
    """
    Run `ytt` to evaluate the AST-based K8s overlays.

    Each variable from the cluster's `variables` block is passed as
    `--data-value key=value`. Output is written to output_dir/manifests.yaml.
    """
    require_tool("ytt")

    variables: dict[str, Any] = cluster.get("variables", {})
    data_args: list[str] = []
    for key, value in variables.items():
        data_args += ["--data-value", f"{key}={value}"]

    output_file = output_dir / "manifests.yaml"
    output_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ytt",
        "-f", str(YTT_TEMPLATE_DIR),
        *data_args,
    ]

    log.info("[ytt] Rendering cluster '%s' → %s", cluster["name"], output_file)

    if dry_run:
        log.info("[DRY-RUN] would run: %s > %s", " ".join(cmd), output_file)
        return

    log.debug("$ %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ},
    )
    output_file.write_text(result.stdout, encoding="utf-8")
    log.debug("ytt wrote %d bytes to %s", len(result.stdout), output_file)


# ── Target: git ───────────────────────────────────────────────────────────────

def distribute_git(cluster: dict[str, Any], rendered_dir: Path, dry_run: bool) -> None:
    """
    Push rendered manifests to a dedicated deploy/<cluster-name> branch.

    Steps:
      1. Create/reset branch deploy/<name> from the current HEAD.
      2. Copy rendered files into the repo root (or a manifests/ sub-path).
      3. Commit and force-push.
    """
    require_tool("git")

    branch = f"deploy/{cluster['name']}"
    log.info("[git] Distributing to branch '%s'", branch)

    # Stash any local changes so we can safely switch branches
    run(["git", "stash", "--include-untracked"], dry_run=dry_run, cwd=REPO_ROOT)

    try:
        # Create (or reset) the deploy branch pointing at current HEAD
        run(
            ["git", "checkout", "-B", branch],
            dry_run=dry_run,
            cwd=REPO_ROOT,
        )

        # Copy rendered manifests into a cluster-specific directory on the branch
        deploy_subdir = REPO_ROOT / "manifests" / cluster["name"]
        if not dry_run:
            if deploy_subdir.exists():
                shutil.rmtree(deploy_subdir)
            shutil.copytree(str(rendered_dir), str(deploy_subdir))

        # Stage, commit, force-push
        run(["git", "add", "-A"], dry_run=dry_run, cwd=REPO_ROOT)
        run(
            [
                "git", "commit",
                "-m", f"chore(deploy): render manifests for {cluster['name']}",
                "--allow-empty",
            ],
            dry_run=dry_run,
            cwd=REPO_ROOT,
        )
        run(
            ["git", "push", "--force-with-lease", "origin", branch],
            dry_run=dry_run,
            cwd=REPO_ROOT,
        )
        log.info("[git] ✓ Pushed manifests to origin/%s", branch)

    finally:
        # Always return to main regardless of success/failure
        run(["git", "checkout", "main"], dry_run=dry_run, cwd=REPO_ROOT, check=False)
        run(["git", "stash", "pop"], dry_run=dry_run, cwd=REPO_ROOT, check=False)


# ── Target: OCI ───────────────────────────────────────────────────────────────

def distribute_oci(cluster: dict[str, Any], rendered_dir: Path, dry_run: bool) -> None:
    """
    Package rendered manifests as a Flux-compatible OCI artifact and push to
    the cluster's configured (or default) OCI registry.

    Uses `flux push artifact` from the Flux CLI.
    The tag is the cluster name, making each cluster's artifacts independently
    pullable by Flux's OCIRepository source.
    """
    require_tool("flux")

    # Per-cluster override or global default
    registry_base = cluster.get("oci_registry") or default_oci_registry()
    tag = cluster["name"]
    artifact_url = f"oci://{registry_base}:{tag}"

    log.info("[oci] Pushing artifact → %s", artifact_url)

    cmd = [
        "flux", "push", "artifact",
        artifact_url,
        "--path", str(rendered_dir),
        "--source", f"git://github.com/{os.environ.get('GITHUB_REPOSITORY', 'sdelrio/homelab-k8s-tpl')}",
        "--revision", os.environ.get("GITHUB_SHA", "local"),
    ]

    run(cmd, dry_run=dry_run)
    log.info("[oci] ✓ Artifact pushed: %s", artifact_url)


# ── Dispatch ─────────────────────────────────────────────────────────────────

ENGINES = {
    "copier": render_copier,
    "ytt": render_ytt,
}

TARGETS = {
    "git": distribute_git,
    "oci": distribute_oci,
}


def process_cluster(cluster: dict[str, Any], base_tmp: Path, dry_run: bool) -> None:
    """Render and distribute a single cluster's manifests."""
    name = cluster["name"]
    engine = cluster.get("engine", "copier")
    target = cluster.get("target", "git")

    log.info("═══ Processing cluster: %s (engine=%s, target=%s) ═══", name, engine, target)

    if engine not in ENGINES:
        log.error("Unknown engine '%s' for cluster '%s'. Valid: %s", engine, name, list(ENGINES))
        raise ValueError(f"Unknown engine: {engine}")

    if target not in TARGETS:
        log.error("Unknown target '%s' for cluster '%s'. Valid: %s", target, name, list(TARGETS))
        raise ValueError(f"Unknown target: {target}")

    # Each cluster gets its own isolated temp directory
    rendered_dir = base_tmp / name
    rendered_dir.mkdir(parents=True, exist_ok=True)

    # 1. Render
    ENGINES[engine](cluster, rendered_dir, dry_run)

    # 2. Distribute
    TARGETS[target](cluster, rendered_dir, dry_run)

    log.info("═══ Done: %s ═══\n", name)


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="GitOps fleet orchestrator — renders and distributes cluster manifests.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--cluster",
        metavar="NAME",
        action="append",
        dest="clusters",
        help="Only process the cluster with this name (repeatable, default: all clusters)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would happen without executing any commands",
    )
    parser.add_argument(
        "--output-dir",
        metavar="DIR",
        help="Override the base temp output directory (default: system temp)",
    )
    parser.add_argument(
        "--inventory",
        metavar="FILE",
        default=str(DEFAULT_INVENTORY),
        help=f"Path to clusters.yaml (default: {DEFAULT_INVENTORY})",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose (DEBUG) logging",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    log.setLevel(logging.DEBUG if args.verbose else logging.INFO)

    # ── Load inventory ────────────────────────────────────────────────────────
    inventory_path = Path(args.inventory)
    if not inventory_path.exists():
        log.error("Inventory file not found: %s", inventory_path)
        sys.exit(1)

    with inventory_path.open("r", encoding="utf-8") as fh:
        inventory = yaml.safe_load(fh)

    clusters: list[dict[str, Any]] = inventory.get("clusters", [])
    if not clusters:
        log.warning("No clusters defined in %s. Nothing to do.", inventory_path)
        return

    # ── Filter ────────────────────────────────────────────────────────────────
    if args.clusters:
        filter_set = set(args.clusters)
        clusters = [c for c in clusters if c["name"] in filter_set]
        if not clusters:
            log.error(
                "No clusters matched the filter %s. Available: %s",
                sorted(filter_set),
                [c["name"] for c in inventory["clusters"]],
            )
            sys.exit(1)

    log.info("Fleet inventory: %d cluster(s) to process", len(clusters))
    if args.dry_run:
        log.info("DRY-RUN mode enabled — no side-effects will occur")

    # ── Temp workspace ────────────────────────────────────────────────────────
    if args.output_dir:
        base_tmp = Path(args.output_dir)
        base_tmp.mkdir(parents=True, exist_ok=True)
        cleanup = False
    else:
        tmp_obj = tempfile.mkdtemp(prefix="gitops-render-")
        base_tmp = Path(tmp_obj)
        cleanup = True

    # ── Process clusters ──────────────────────────────────────────────────────
    errors: list[str] = []
    for cluster in clusters:
        try:
            process_cluster(cluster, base_tmp, dry_run=args.dry_run)
        except Exception as exc:  # noqa: BLE001
            log.error("Failed to process cluster '%s': %s", cluster.get("name", "?"), exc)
            errors.append(cluster.get("name", "?"))

    # ── Cleanup ───────────────────────────────────────────────────────────────
    if cleanup and not args.dry_run:
        shutil.rmtree(base_tmp, ignore_errors=True)

    # ── Exit status ───────────────────────────────────────────────────────────
    if errors:
        log.error("The following clusters failed: %s", errors)
        sys.exit(1)

    log.info("All clusters processed successfully.")


if __name__ == "__main__":
    main()
