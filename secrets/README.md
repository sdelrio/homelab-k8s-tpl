# Secrets directory — SOPS + Age encrypted files
#
# Structure:
#   secrets/
#   ├── dev/        # Encrypted with the DEV Age key
#   ├── prod/       # Encrypted with the PROD Age key
#   └── shared/     # Encrypted with both keys (multi-recipient)
#
# ── Quick-start ──────────────────────────────────────────────────────────────
#
# 1. Generate keys (one-time):
#       ./scripts/keygen.sh
#    This creates keys/dev.key and keys/prod.key, then prints the public keys
#    to patch into .sops.yaml automatically (or shows instructions if run
#    in dry-run mode).
#
# 2. Encrypt a new secret:
#       sops -e -i secrets/dev/my-secret.yaml
#       sops -e -i secrets/prod/db-credentials.yaml
#
# 3. Edit an existing secret:
#       sops secrets/dev/my-secret.yaml
#
# 4. Decrypt (CI / rendering):
#       export SOPS_AGE_KEY_FILE=keys/dev.key
#       sops -d secrets/dev/my-secret.yaml
#
# ── IMPORTANT ────────────────────────────────────────────────────────────────
# Private key files (keys/*.key) are listed in .gitignore and must NEVER be
# committed. Store them in a password manager or a secure secret store
# (e.g., 1Password, HashiCorp Vault, GitHub Actions encrypted secrets).
