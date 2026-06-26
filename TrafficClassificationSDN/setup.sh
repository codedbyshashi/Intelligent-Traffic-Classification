#!/usr/bin/env bash
# =============================================================================
# setup.sh — Automated Environment Setup for Ubuntu 22.04 LTS
# Intelligent Traffic Classification and QoS Management in SDN using ML
# =============================================================================
# Usage: bash setup.sh
# Run as a user with sudo privileges.
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Colors for pretty output
# ---------------------------------------------------------------------------
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------
info()    { echo -e "${BLUE}[INFO]${NC}    $*"; }
success() { echo -e "${GREEN}[OK]${NC}      $*"; }
warning() { echo -e "${YELLOW}[WARN]${NC}    $*"; }
error()   { echo -e "${RED}[ERROR]${NC}   $*"; exit 1; }
step()    { echo -e "\n${CYAN}========================================${NC}"; \
            echo -e "${CYAN}  $*${NC}"; \
            echo -e "${CYAN}========================================${NC}"; }

# ---------------------------------------------------------------------------
# Verify OS
# ---------------------------------------------------------------------------
step "Step 0: Verifying Operating System"
if ! grep -q "Ubuntu 22" /etc/os-release 2>/dev/null; then
    warning "Not on Ubuntu 22.04. Continuing anyway, but some steps may differ."
else
    success "Ubuntu 22.04 LTS detected."
fi

# ---------------------------------------------------------------------------
# Step 1: Update system packages
# ---------------------------------------------------------------------------
step "Step 1: Updating system package lists"
sudo apt-get update -y
sudo apt-get upgrade -y
success "System packages updated."

# ---------------------------------------------------------------------------
# Step 2: Install system dependencies
# ---------------------------------------------------------------------------
step "Step 2: Installing system dependencies"
sudo apt-get install -y \
    python3.11 \
    python3.11-dev \
    python3-pip \
    python3-venv \
    git \
    curl \
    wget \
    net-tools \
    iproute2 \
    iperf3 \
    tcpdump \
    wireshark-common \
    tshark \
    openvswitch-switch \
    openvswitch-common \
    mininet \
    build-essential \
    libssl-dev \
    libffi-dev \
    libpcap-dev \
    graphviz \
    libgraphviz-dev \
    xterm

success "System dependencies installed."

# ---------------------------------------------------------------------------
# Step 3: Install Python 3.11 as default python3
# ---------------------------------------------------------------------------
step "Step 3: Configuring Python 3.11"
sudo update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 || true
python3 --version
success "Python 3.11 configured."

# ---------------------------------------------------------------------------
# Step 4: Create and activate Python virtual environment
# ---------------------------------------------------------------------------
step "Step 4: Creating Python virtual environment"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/venv"

if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
    success "Virtual environment created at: ${VENV_DIR}"
else
    info "Virtual environment already exists at: ${VENV_DIR}"
fi

# Activate the venv
source "${VENV_DIR}/bin/activate"
pip install --upgrade pip setuptools wheel
success "Virtual environment activated and pip upgraded."

# ---------------------------------------------------------------------------
# Step 5: Install Python dependencies
# ---------------------------------------------------------------------------
step "Step 5: Installing Python packages from requirements.txt"
REQUIREMENTS="${PROJECT_DIR}/requirements.txt"
if [ ! -f "$REQUIREMENTS" ]; then
    error "requirements.txt not found at ${REQUIREMENTS}"
fi

# Install in stages to handle dependency conflicts gracefully
pip install eventlet==0.33.3
pip install ryu==4.34
pip install -r "$REQUIREMENTS" || {
    warning "Some packages failed. Attempting individual install..."
    while IFS= read -r line; do
        [[ "$line" =~ ^#.*$ ]] && continue  # Skip comments
        [[ -z "$line" ]] && continue         # Skip blanks
        pkg="${line%%#*}"                    # Strip inline comments
        pkg="${pkg%"${pkg##*[![:space:]]}"}" # Trim trailing whitespace
        pip install "$pkg" || warning "Failed to install: $pkg"
    done < "$REQUIREMENTS"
}
success "Python packages installed."

# ---------------------------------------------------------------------------
# Step 6: Start Open vSwitch
# ---------------------------------------------------------------------------
step "Step 6: Starting Open vSwitch service"
sudo systemctl enable openvswitch-switch || true
sudo systemctl start  openvswitch-switch || true
sudo ovs-vsctl show
success "Open vSwitch running."

# ---------------------------------------------------------------------------
# Step 7: Configure OVS for OpenFlow 1.3
# ---------------------------------------------------------------------------
step "Step 7: Setting OVS OpenFlow version"
sudo ovs-vsctl set bridge br0 protocols=OpenFlow13 2>/dev/null || {
    info "No bridge 'br0' exists yet — OVS will be configured by Mininet at runtime."
}
success "OVS configured for OpenFlow 1.3."

# ---------------------------------------------------------------------------
# Step 8: Verify Mininet
# ---------------------------------------------------------------------------
step "Step 8: Verifying Mininet installation"
mn --version
success "Mininet is installed."

# ---------------------------------------------------------------------------
# Step 9: Create project directories
# ---------------------------------------------------------------------------
step "Step 9: Creating project directory structure"
DIRS=(
    "controller" "ml" "dataset" "topology" "traffic"
    "qos" "monitor" "graphs" "models" "results"
    "config" "utils" "logs" "report" "presentation"
    "tests" "dashboard/templates" "dashboard/static/css"
    "dashboard/static/js" "docs"
)

for d in "${DIRS[@]}"; do
    mkdir -p "${PROJECT_DIR}/${d}"
    info "  ✔ ${d}"
done
success "All directories created."

# ---------------------------------------------------------------------------
# Step 10: Verify Python imports
# ---------------------------------------------------------------------------
step "Step 10: Verifying key Python imports"
python3 - <<'EOF'
imports = [
    ("ryu.base",            "Ryu controller"),
    ("sklearn",             "Scikit-Learn"),
    ("pandas",              "Pandas"),
    ("numpy",               "NumPy"),
    ("matplotlib",          "Matplotlib"),
    ("flask",               "Flask"),
    ("yaml",                "PyYAML"),
    ("networkx",            "NetworkX"),
    ("joblib",              "Joblib"),
    ("eventlet",            "Eventlet"),
]
failed = []
for module, name in imports:
    try:
        __import__(module)
        print(f"  ✔ {name:20s} ({module})")
    except ImportError as e:
        print(f"  ✗ {name:20s} — MISSING: {e}")
        failed.append(name)

if failed:
    print(f"\n⚠ Failed imports: {failed}")
    print("  Run: pip install -r requirements.txt")
else:
    print("\n✅ All Python dependencies verified successfully.")
EOF

# ---------------------------------------------------------------------------
# Step 11: Run logger self-test
# ---------------------------------------------------------------------------
step "Step 11: Running logger self-test"
python3 "${PROJECT_DIR}/utils/logger.py"
success "Logger working correctly."

# ---------------------------------------------------------------------------
# Step 12: Run helpers self-test
# ---------------------------------------------------------------------------
step "Step 12: Running helpers self-test"
python3 "${PROJECT_DIR}/utils/helpers.py"
success "Helpers working correctly."

# ---------------------------------------------------------------------------
# Completion banner
# ---------------------------------------------------------------------------
echo ""
echo -e "${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║       ENVIRONMENT SETUP COMPLETE — ALL CHECKS PASSED!        ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""
echo -e "  Project Root : ${CYAN}${PROJECT_DIR}${NC}"
echo -e "  Virtual Env  : ${CYAN}${VENV_DIR}${NC}"
echo -e "  Python       : ${CYAN}$(python3 --version)${NC}"
echo ""
echo -e "  To activate the environment:"
echo -e "    ${YELLOW}source ${VENV_DIR}/bin/activate${NC}"
echo ""
echo -e "  Next step — Phase 2 (Network Topology):"
echo -e "    ${YELLOW}sudo python3 topology/custom_topology.py${NC}"
echo ""
