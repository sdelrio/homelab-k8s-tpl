# Makefile — Developer convenience targets
#
# Prerequisites:
#   python3, pyyaml, copier, ytt, flux, sops, age-keygen, git
#
# Quick-start:
#   make setup        — generate Age keys + patch .sops.yaml
#   make render-dry   — validate the full render pipeline locally
#   make render       — run full render (writes to /tmp, no git push)

SHELL       := /bin/bash
PYTHON      := python3
SCRIPT      := scripts/render.py
INVENTORY   := inventory/clusters.yaml

# Colours
CYAN  := \033[0;36m
BOLD  := \033[1m
RESET := \033[0m

.DEFAULT_GOAL := help

##@ Setup

.PHONY: setup
setup: ## Generate Age key pairs and patch .sops.yaml
	@echo -e "$(CYAN)$(BOLD)Generating SOPS + Age keys...$(RESET)"
	@chmod +x scripts/keygen.sh
	@./scripts/keygen.sh

.PHONY: setup-dry
setup-dry: ## Dry-run keygen (shows what would happen, no files written)
	@chmod +x scripts/keygen.sh
	@./scripts/keygen.sh --dry-run

.PHONY: activate
activate: ## Show command to activate mise in the current shell
	@echo 'eval "$$(mise activate $$(basename $$SHELL))"'

##@ Rendering

.PHONY: render
render: ## Render all clusters (reads inventory, no git/OCI push)
	@echo -e "$(CYAN)$(BOLD)Rendering all clusters...$(RESET)"
	$(PYTHON) $(SCRIPT)

.PHONY: render-dry
render-dry: ## Dry-run render (shows commands, no side-effects)
	@echo -e "$(CYAN)$(BOLD)[DRY-RUN] Rendering all clusters...$(RESET)"
	$(PYTHON) $(SCRIPT) --dry-run --verbose

.PHONY: render-cluster
## Render a specific cluster: make render-cluster CLUSTER=dev-edge-cluster
render-cluster:
ifndef CLUSTER
	$(error CLUSTER is not set. Usage: make render-cluster CLUSTER=<name>)
endif
	$(PYTHON) $(SCRIPT) --cluster $(CLUSTER) --verbose

.PHONY: render-cluster-dry
## Dry-run a specific cluster: make render-cluster-dry CLUSTER=dev-edge-cluster
render-cluster-dry:
ifndef CLUSTER
	$(error CLUSTER is not set. Usage: make render-cluster-dry CLUSTER=<name>)
endif
	$(PYTHON) $(SCRIPT) --cluster $(CLUSTER) --dry-run --verbose

##@ Secrets

.PHONY: encrypt
## Encrypt a file with SOPS: make encrypt FILE=secrets/dev/mysecret.yaml
encrypt:
ifndef FILE
	$(error FILE is not set. Usage: make encrypt FILE=secrets/dev/mysecret.yaml)
endif
	sops -e -i $(FILE)

.PHONY: decrypt
## Decrypt a file with SOPS: make decrypt FILE=secrets/dev/mysecret.yaml
decrypt:
ifndef FILE
	$(error FILE is not set. Usage: make decrypt FILE=secrets/dev/mysecret.yaml)
endif
	sops -d $(FILE)

.PHONY: edit
## Edit an encrypted file: make edit FILE=secrets/dev/mysecret.yaml
edit:
ifndef FILE
	$(error FILE is not set. Usage: make edit FILE=secrets/dev/mysecret.yaml)
endif
	sops $(FILE)

##@ Validation

.PHONY: lint-ytt
lint-ytt: ## Lint/validate the ytt overlay (does not write any output)
	@echo -e "$(CYAN)Validating ytt overlay...$(RESET)"
	ytt -f templates/ytt/gateway-cilium.yaml \
	    --data-value namespace=lint-test \
	    --data-value gateway_name=lint-gw \
	    --data-value backend_service=lint-svc \
	    --data-value backend_port=8080 \
	    > /dev/null && echo "✓ ytt overlay is valid"

.PHONY: lint-py
lint-py: ## Lint render.py with ruff (pip install ruff)
	@command -v ruff >/dev/null 2>&1 || { echo "ruff not found. pip install ruff"; exit 1; }
	ruff check scripts/render.py

.PHONY: lint
lint: lint-ytt lint-py ## Run all linters

##@ Utilities

.PHONY: matrix
matrix: ## Test cluster matrix extraction via ytt (simulate workflow output)
	@ytt --data-values-file $(INVENTORY) \
	    --data-value requested="$(CLUSTER)" \
	    -f templates/ytt/extract-clusters.ytt.yaml \
	    --output json

.PHONY: list-clusters
list-clusters: ## List all clusters defined in inventory/clusters.yaml
	@ytt --data-values-file $(INVENTORY) \
	    --data-value requested="" \
	    -f templates/ytt/extract-clusters.ytt.yaml \
	    --output yaml

.PHONY: clean
clean: ## Remove local render output (leaves keys/ and secrets/ intact)
	rm -rf /tmp/gitops-render-*

##@ Help

.PHONY: help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\n$(BOLD)Usage:$(RESET)\n  make $(CYAN)<target>$(RESET)\n"} \
	      /^[a-zA-Z_0-9-]+:.*?##/ { printf "  $(CYAN)%-22s$(RESET) %s\n", $$1, $$2 } \
	      /^##@/ { printf "\n$(BOLD)%s$(RESET)\n", substr($$0, 5) }' $(MAKEFILE_LIST)
