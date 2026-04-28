#!/usr/bin/env bash
# scripts/keygen.sh — Age key-pair generator for SOPS secrets management
#
# Usage:
#   ./scripts/keygen.sh [--dry-run]
#
# What it does:
#   1. Generates a dev and a prod Age key pair.
#   2. Saves private keys to keys/ (git-ignored).
#   3. Patches the placeholder public keys in .sops.yaml automatically.
#   4. Prints a summary of what to do next.
#
# Prerequisites: age-keygen  (brew install age  OR  apt install age)

set -euo pipefail

# ── Colours ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
RESET='\033[0m'

DRY_RUN=false
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=true

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KEYS_DIR="${REPO_ROOT}/keys"
SOPS_YAML="${REPO_ROOT}/.sops.yaml"

# ── Preflight checks ─────────────────────────────────────────────────────────
if ! command -v age-keygen &>/dev/null; then
  echo -e "${RED}ERROR:${RESET} 'age-keygen' not found."
  echo ""
  echo "Install it with:"
  echo "  macOS:  brew install age"
  echo "  Linux:  apt install age  OR  https://github.com/FiloSottile/age/releases"
  exit 1
fi

echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════╗${RESET}"
echo -e "${CYAN}${BOLD}║   SOPS + Age Key Generator                  ║${RESET}"
echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════╝${RESET}"
echo ""
[[ "$DRY_RUN" == "true" ]] && echo -e "${YELLOW}[DRY-RUN] No files will be written.${RESET}\n"

# ── Helper: generate one key pair ────────────────────────────────────────────
generate_keypair() {
  local env_name="$1"      # e.g. "dev"
  local key_file="${KEYS_DIR}/${env_name}.key"

  echo -e "${BOLD}Generating ${env_name} key pair...${RESET}"

  if [[ "$DRY_RUN" == "true" ]]; then
    # Show what would happen
    local sample_pub="age1$(openssl rand -hex 28 2>/dev/null || echo 'SAMPLE_PUBLIC_KEY')"
    echo -e "  ${GREEN}[DRY-RUN]${RESET} Would write private key → ${key_file}"
    echo -e "  ${GREEN}[DRY-RUN]${RESET} Public key would be: ${sample_pub}"
    echo "$sample_pub"
    return
  fi

  mkdir -p "${KEYS_DIR}"
  chmod 700 "${KEYS_DIR}"

  if [[ -f "$key_file" ]]; then
    echo -e "  ${YELLOW}Key already exists at ${key_file}. Skipping generation.${RESET}"
    # Extract existing public key
    grep "^# public key:" "$key_file" | awk '{print $NF}'
    return
  fi

  # Generate and capture the public key
  age-keygen -o "$key_file" 2>/dev/null
  chmod 600 "$key_file"

  local pub_key
  pub_key=$(grep "^# public key:" "$key_file" | awk '{print $NF}')

  echo -e "  ${GREEN}✓${RESET} Private key: ${key_file}"
  echo -e "  ${GREEN}✓${RESET} Public key:  ${pub_key}"
  echo "$pub_key"
}

# ── Generate keys ─────────────────────────────────────────────────────────────
DEV_PUB=$(generate_keypair "dev")
echo ""
PROD_PUB=$(generate_keypair "prod")
echo ""

# ── Patch .sops.yaml ─────────────────────────────────────────────────────────
if [[ -f "$SOPS_YAML" ]]; then
  if [[ "$DRY_RUN" == "true" ]]; then
    echo -e "${YELLOW}[DRY-RUN]${RESET} Would patch ${SOPS_YAML}:"
    echo "  DEV  placeholder → ${DEV_PUB}"
    echo "  PROD placeholder → ${PROD_PUB}"
  else
    echo -e "${BOLD}Patching .sops.yaml with public keys...${RESET}"
    # Replace placeholder strings in .sops.yaml
    sed -i.bak \
      "s|age1REPLACE_WITH_DEV_PUBLIC_KEY|${DEV_PUB}|g" \
      "$SOPS_YAML"
    sed -i.bak \
      "s|age1REPLACE_WITH_PROD_PUBLIC_KEY|${PROD_PUB}|g" \
      "$SOPS_YAML"
    rm -f "${SOPS_YAML}.bak"
    echo -e "  ${GREEN}✓${RESET} .sops.yaml updated."
  fi
else
  echo -e "${YELLOW}WARNING:${RESET} .sops.yaml not found at ${SOPS_YAML}. Skipping patch."
fi

# ── .gitignore guard ─────────────────────────────────────────────────────────
GITIGNORE="${REPO_ROOT}/.gitignore"
if [[ "$DRY_RUN" == "false" ]] && ! grep -q "^keys/" "$GITIGNORE" 2>/dev/null; then
  echo "keys/" >> "$GITIGNORE"
  echo -e "  ${GREEN}✓${RESET} Added 'keys/' to .gitignore"
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo -e "${CYAN}${BOLD}════════════════════════════════════════════════${RESET}"
echo -e "${BOLD}Summary${RESET}"
echo -e "${CYAN}${BOLD}════════════════════════════════════════════════${RESET}"
echo ""
echo -e "  Dev  public key : ${GREEN}${DEV_PUB}${RESET}"
echo -e "  Prod public key : ${GREEN}${PROD_PUB}${RESET}"
echo ""
echo -e "${BOLD}Next steps:${RESET}"
echo ""
echo "  1. Store your private keys securely (password manager / vault):"
echo "     keys/dev.key"
echo "     keys/prod.key"
echo ""
echo "  2. Add the private key as a GitHub Actions secret:"
echo "     Settings → Secrets → New secret"
echo "     Name: SOPS_AGE_KEY_DEV   Value: <contents of keys/dev.key>"
echo "     Name: SOPS_AGE_KEY_PROD  Value: <contents of keys/prod.key>"
echo ""
echo "  3. Encrypt your first secret:"
echo "     sops -e -i secrets/dev/example.yaml"
echo ""
echo -e "${GREEN}${BOLD}Done! Your SOPS + Age setup is ready.${RESET}"
