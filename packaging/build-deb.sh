#!/usr/bin/env bash
# Builds homeguard-hub_<version>_all.deb — the hub installer.
# Usage: packaging/build-deb.sh [version]
set -euo pipefail

VERSION="${1:-0.1.0}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKG="$(mktemp -d)/homeguard-hub_${VERSION}_all"

# --- layout ---
install -d "$PKG/DEBIAN" "$PKG/opt/homeguard-hub" "$PKG/etc/homeguard" \
           "$PKG/lib/systemd/system"
install -m 644 "$ROOT/hub/capture.py" "$ROOT/hub/blocker.py" "$PKG/opt/homeguard-hub/"
install -m 644 "$ROOT/hub/config.example.env" "$PKG/etc/homeguard/hub.env"
install -m 644 "$ROOT/packaging/homeguard-hub.service" "$PKG/lib/systemd/system/"

# --- control ---
cat > "$PKG/DEBIAN/control" <<EOF
Package: homeguard-hub
Version: ${VERSION}
Section: net
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-scapy, nftables
Maintainer: HomeGuard Team <team@example.org>
Description: HomeGuard hub - monitors smart-home traffic metadata
 Captures which servers each device contacts, reports the metadata to the
 HomeGuard server and enforces block rules. Runs as a systemd service.
EOF

# --- post-install: enable and start the service ---
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
systemctl daemon-reload || true
systemctl enable homeguard-hub.service || true
echo "HomeGuard hub installed. Edit /etc/homeguard/hub.env, then:"
echo "  sudo systemctl start homeguard-hub"
EOF
chmod 755 "$PKG/DEBIAN/postinst"

cat > "$PKG/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
systemctl stop homeguard-hub.service || true
systemctl disable homeguard-hub.service || true
EOF
chmod 755 "$PKG/DEBIAN/prerm"

# --- build ---
dpkg-deb --build --root-owner-group "$PKG"
mkdir -p "$ROOT/dist"
mv "${PKG}.deb" "$ROOT/dist/"
echo "Built: dist/homeguard-hub_${VERSION}_all.deb"
echo "Install with: sudo apt install ./dist/homeguard-hub_${VERSION}_all.deb"
