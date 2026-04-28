## Agents Overview

**Role:** Principal Cloud Native Architect (Edge Computing & GitOps).

**Objective:** Initialize a universal GitOps template repository for high‑scale edge deployments using Kubernetes 1.35, Cilium, and Gateway API. The system must support both Git branch and OCI artifact distribution.

**Repository Structure:**
- `inventory/clusters.yaml` – fleet source of truth.
- `templates/copier/` – Jinja2 scaffolding.
- `templates/ytt/` – YTT overlays.
- `scripts/render.py` – orchestration script.
- `secrets/` – SOPS‑encrypted files.
- `mise.toml` – tool and environment manager (Python, ytt, flux, age, etc).

**Core Requirements:**
- **Inventory Schema:** name, environment, target (git/oci), engine (copier/ytt), variables.
- **Distribution Logic:**
  - `target: git` → render manifests, push to `deploy/<cluster>` branch.
  - `target: oci` → package as Flux‑compatible OCI artifact, push to GHCR.
- **Networking:** Assume Cilium, use Gateway API (`Gateway`, `HTTPRoute`).
- **Secrets:** `.sops.yaml` mapping Age keys to cluster paths.

**Deliverables:**
1. `render.py` – engine selection and deployment logic.
2. GitHub Action `fleet-sync.yml` – triggers on `main` changes.
3. Sample YTT overlay for a Cilium L7 LoadBalancer via Gateway API.
4. Sample Copier template for a basic HelmRelease.

**Next Steps:** Review the generated `render.py` implementation, then verify the Cilium L7 LoadBalancer configuration.

## Golden Rules

- No raw YAML in `clusters/`—everything must be rendered from `templates/`.
- OCI is for Production; Branches are for Dev.
- If it’s a secret, it must be encrypted with Age via SOPS before hitting Git.
- Gateway API is the only allowed networking entry point.
