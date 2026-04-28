## Initial Prompt

**Role:** You are a Principal Cloud Native Architect specializing in Edge Computing and GitOps.

**Objective:** Initialize a "Universal GitOps Template" repository designed for high-scale edge deployments. The system must manage Kubernetes 1.35 clusters using Cilium and Gateway API. It must support a hybrid templating model (Copier for scaffolding and Carvel `ytt` for AST-based K8s patching) and handle secrets via SOPS + Age.

**Repository Structure to Initialize:**
1.  `inventory/clusters.yaml`: The source of truth for the fleet.
2.  `templates/copier/`: A base directory for Jinja2-style text templating.
3.  `templates/ytt/`: A base directory for Kubernetes-native overlays.
4.  `scripts/render.py`: A Python orchestrator that reads `clusters.yaml` and executes the correct engine.
5.  `secrets/`: Structured directory for SOPS-encrypted files.

**Core Technical Requirements:**
* **Inventory Schema:** `clusters.yaml` should define cluster name, environment (dev/prod), target (git/oci), engine (copier/ytt), and a `variables` block.
* **The Distribution Logic:**
    * If `target: git`, the CI must render the manifests and push them to a branch named `deploy/[cluster-name]`.
    * If `target: oci`, the CI must package the rendered manifests as a Flux-compatible OCI artifact and push to GHCR.
* **Networking:** All templates should assume **Cilium** is present and use **Gateway API** (`Gateway`, `HTTPRoute`) instead of Ingress.
* **Secrets:** Implement a `.sops.yaml` that maps Age public keys to specific cluster paths.

**Deliverables:**
1.  The Python orchestration script (`render.py`) to handle the logic.
2.  A GitHub Action workflow (`fleet-sync.yml`) that triggers on merges to `main`.
3.  A sample `ytt` overlay that configures a Cilium `L7 LoadBalancer` via Gateway API.
4.  A sample `copier` template for a basic HelmRelease.

---

## Reference Implementation: GitHub Action Workflow
*Antigravity should generate something similar to this, but ensure it handles the "OCI vs Branch" logic.*

```yaml
name: Fleet Sync Orchestrator
on:
  push:
    branches: [ main ]
    paths:
      - 'inventory/clusters.yaml'
      - 'templates/**'
      - 'secrets/**'

jobs:
  render-and-deploy:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      packages: write
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: Install Tools
        run: |
          pip install copier
          curl -L https://carvel.dev/install.sh | bash
          curl -s https://fluxcd.io/install.sh | sudo bash

      - name: Process Fleet Inventory
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: |
          # This script (to be generated) loops through clusters.yaml
          # 1. Runs 'copier' or 'ytt' based on 'engine'
          # 2. If 'target: git' -> git checkout -B deploy/cluster-name && git push
          # 3. If 'target: oci' -> flux push artifact oci://ghcr.io/${{ github.repository }}/manifests:cluster-name
          python3 scripts/render.py
```

### Why this works for your "Edge Lead" persona:
1.  **Strict Decoupling:** The `render.py` script acts as a "Controller-in-CI." It ensures that your `main` branch stays clean while the dirty work of YAML expansion happens in ephemeral CI steps.
2.  **Gateway API First:** By explicitly telling the AI to use `HTTPRoute`, you avoid the "Ingress debt" common in older GitOps templates.
3.  **OCI Scaling:** The `flux push artifact` command is significantly faster and more reliable for 100+ edge nodes than standard Git clones, as it leverages the container registry's distribution power and layer caching.

**Next Step:** Once Antigravity generates the `render.py` logic, I recommend we review the **Cilium L7 LoadBalancer** configuration to ensure your Edge API Gateway is properly exposed.