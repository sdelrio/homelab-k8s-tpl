# homelab-k8s-tpl

> **Universal GitOps Template** — High-scale edge Kubernetes deployments with a hybrid templating model, Cilium + Gateway API networking, and SOPS+Age secrets management.

[![Fleet Sync](https://github.com/sdelrio/homelab-k8s-tpl/actions/workflows/fleet-sync.yml/badge.svg)](https://github.com/sdelrio/homelab-k8s-tpl/actions/workflows/fleet-sync.yml)

> [!TIP]
> **First thing to run locally** — after cloning, run this single command to generate your Age key pairs and auto-patch `.sops.yaml`:
> ```bash
> make setup
> ```

---


## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│  main branch                                                 │
│                                                              │
│  inventory/clusters.yaml  ◄── Source of truth for fleet     │
│  templates/               ◄── Copier (Jinja2) + ytt overlays│
│  secrets/                 ◄── SOPS+Age encrypted files       │
│  scripts/render.py        ◄── Controller-in-CI               │
└──────────────┬───────────────────────────────────────────────┘
               │ push to main
               ▼
┌──────────────────────────────────────────────────────────────┐
│  GitHub Actions · fleet-sync.yml                             │
│                                                              │
│  Per-cluster matrix job:                                     │
│    1. Render (copier OR ytt)                                 │
│    2. Distribute:                                            │
│         target: git ──► branch deploy/<cluster-name>        │
│         target: oci ──► ghcr.io/<repo>/manifests:<cluster>  │
└──────────────────────────────────────────────────────────────┘
               │                         │
               ▼                         ▼
    ┌──────────────────┐      ┌──────────────────────┐
    │  Flux · GitRepo  │      │  Flux · OCIRepository│
    │  watches branch  │      │  pulls OCI artifact  │
    └──────────────────┘      └──────────────────────┘
               │                         │
               └──────────┬──────────────┘
                           ▼
                  Kubernetes Cluster
                  (Cilium + Gateway API)
```

---

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | ≥ 3.11 | `brew install python` |
| PyYAML | any | `pip install pyyaml` |
| Copier | ≥ 9.0 | `pip install copier` |
| ytt (Carvel) | ≥ 0.50 | `brew tap carvel-dev/carvel && brew install ytt` |
| Flux CLI | ≥ 2.0 | `brew install fluxcd/tap/flux` |
| SOPS | ≥ 3.9 | `brew install sops` |
| age / age-keygen | ≥ 1.1 | `brew install age` |

> [!TIP]
> **Use mise for automatic tool management** — This repository includes a `mise.toml` file. If you have [mise](https://mise.jdx.dev) installed, simply run `mise install` to get all the required tools with the correct versions.

---

## Quick Start

> [!TIP]
> **First thing to run locally** — after cloning, this single command generates your Age key pairs and patches `.sops.yaml` automatically:
> ```bash
> make setup
> ```

### 1 · Clone and generate secrets keys

```bash
git clone https://github.com/sdelrio/homelab-k8s-tpl.git
cd homelab-k8s-tpl

# Generate dev + prod Age key pairs and auto-patch .sops.yaml
make setup
```

The `keys/` directory is **git-ignored**. Back the private keys up somewhere safe (password manager, Vault, 1Password).

### 2 · Add private keys as GitHub Actions secrets

In **Settings → Secrets and variables → Actions**, create:

| Secret name | Value |
|---|---|
| `SOPS_AGE_KEY_DEV` | Contents of `keys/dev.key` |
| `SOPS_AGE_KEY_PROD` | Contents of `keys/prod.key` |

### 3 · Add a cluster

Edit `inventory/clusters.yaml`:

```yaml
clusters:
  - name: my-new-cluster
    environment: prod
    target: oci                                 # or: git
    engine: ytt                                  # or: copier
    # oci_registry: "registry.example.com/ns/manifests"  # optional override
    variables:
      namespace: my-ns
      gateway_name: my-gateway
      backend_service: my-app
      backend_port: 8080
```

Push to `main` — the GitHub Actions workflow detects the change and renders + distributes automatically.

### 4 · Validate locally (dry-run)

```bash
# Dry-run all clusters
make render-dry

# Dry-run a single cluster
make render-cluster-dry CLUSTER=dev-edge-cluster

# List all clusters
make list-clusters
```

---

## Repository Structure

```
.
├── .github/
│   └── workflows/
│       └── fleet-sync.yml      # CI: render + distribute per cluster
├── .sops.yaml                  # SOPS Age key → path-glob rules
├── inventory/
│   └── clusters.yaml           # ← Fleet source of truth
├── keys/                       # Age private keys (git-ignored)
├── Makefile                    # Developer convenience targets
├── scripts/
│   ├── keygen.sh               # Age key-pair generator
│   └── render.py               # Fleet orchestrator
├── secrets/
│   ├── dev/                    # SOPS-encrypted dev secrets
│   ├── prod/                   # SOPS-encrypted prod secrets
│   └── shared/                 # Multi-recipient encrypted secrets
└── templates/
    ├── copier/
    │   ├── copier.yaml         # Copier project config
    │   └── helmrelease.yaml.jinja  # Jinja2 HelmRelease + Gateway template
    └── ytt/
        └── gateway-cilium.yaml # ytt overlay: Gateway API + CiliumNetworkPolicy
```

---

## Templating Engines

### Copier (Jinja2)

Best for: standard Helm-based apps where you want a familiar text-substitution model.

```bash
# Render locally (interactive)
copier copy templates/copier/ /tmp/my-render

# Render non-interactively (CI-style)
copier copy templates/copier/ /tmp/my-render \
  --defaults \
  --data namespace=staging \
  --data chart_name=my-app \
  --data chart_version=1.0.0
```

Output includes a `HelmRelease`, `HelmRepository`, `Gateway`, and `HTTPRoute`.

### ytt (Carvel)

Best for: complex overlays where you need programmatic logic (conditionals, loops, assertions) directly in YAML.

```bash
# Validate the overlay
make lint-ytt

# Render to stdout
ytt -f templates/ytt/gateway-cilium.yaml \
    --data-value namespace=edge-prod \
    --data-value gateway_name=prod-gw \
    --data-value backend_service=my-api \
    --data-value backend_port=8080
```

Output includes a `Gateway`, `HTTPRoute`, and `CiliumNetworkPolicy` (L7 HTTP rules).

---

## Secrets Management

SOPS encrypts secret files in-place. Age is the key provider (no KMS dependency).

```bash
# Encrypt a new secret
make encrypt FILE=secrets/dev/my-secret.yaml

# Edit an encrypted secret (opens $EDITOR)
make edit FILE=secrets/dev/my-secret.yaml

# Decrypt to stdout
make decrypt FILE=secrets/dev/my-secret.yaml
```

Key rules are defined in `.sops.yaml`:
- `secrets/dev/**` → encrypted with the DEV key
- `secrets/prod/**` → encrypted with the PROD key  
- `secrets/shared/**` → encrypted with both keys (multi-recipient)

---

## Networking: Cilium + Gateway API

All templates use **Gateway API** (`Gateway`, `HTTPRoute`) instead of `Ingress`. This means:

- No `networking.k8s.io/v1 Ingress` objects anywhere in the repo.
- The `cilium` GatewayClass is assumed to be installed (via the Cilium Helm chart with `gatewayAPI.enabled=true`).
- `CiliumNetworkPolicy` L7 rules enforce HTTP method-level access control at the Cilium sidecar level, complementing Gateway-level routing.

### Installing Cilium with Gateway API

```bash
helm install cilium cilium/cilium \
  --namespace kube-system \
  --set gatewayAPI.enabled=true \
  --set kubeProxyReplacement=true \
  --version 1.16.0
```

---

## Distribution Targets

### `target: git` — Deploy branch

The rendered manifests are committed to a branch named `deploy/<cluster-name>`. A Flux `GitRepository` source on the cluster watches that branch.

```yaml
# On the cluster — Flux GitRepository source
apiVersion: source.toolkit.fluxcd.io/v1
kind: GitRepository
metadata:
  name: homelab-fleet
  namespace: flux-system
spec:
  interval: 1m
  url: https://github.com/sdelrio/homelab-k8s-tpl
  ref:
    branch: deploy/dev-edge-cluster
```

### `target: oci` — OCI Artifact

The rendered manifests are packaged as a Flux-compatible OCI artifact and pushed to the cluster's configured registry (default: `ghcr.io/sdelrio/homelab-k8s-tpl/manifests:<cluster-name>`). Override per cluster with the `oci_registry` field.

```yaml
# On the cluster — Flux OCIRepository source
apiVersion: source.toolkit.fluxcd.io/v1beta2
kind: OCIRepository
metadata:
  name: homelab-fleet
  namespace: flux-system
spec:
  interval: 5m
  url: oci://ghcr.io/sdelrio/homelab-k8s-tpl/manifests
  ref:
    tag: prod-edge-cluster
  secretRef:
    name: ghcr-auth
```

> **Why OCI for edge?** OCI artifacts scale significantly better than Git for 100+ node fleets — container registry distribution handles concurrent pulls via layer caching, without rate-limiting or `git clone` overhead.

---

## Makefile Reference

```
make setup              Generate Age keys + patch .sops.yaml
make setup-dry          Dry-run keygen (shows what would happen)
make render             Render all clusters
make render-dry         Dry-run render (no side-effects)
make render-cluster     Render one cluster: CLUSTER=<name>
make render-cluster-dry Dry-run one cluster: CLUSTER=<name>
make encrypt            Encrypt a file: FILE=secrets/dev/x.yaml
make decrypt            Decrypt a file: FILE=secrets/dev/x.yaml
make edit               Edit encrypted file: FILE=secrets/dev/x.yaml
make lint               Run all linters (ytt + ruff)
make lint-ytt           Validate ytt overlay
make lint-py            Lint render.py with ruff
make list-clusters      List all clusters from inventory
make clean              Remove local render temp files
```
