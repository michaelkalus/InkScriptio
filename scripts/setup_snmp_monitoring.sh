#!/bin/bash
# ============================================================================
# SNMP Monitoring Setup for InkScriptio Server
# Compatible with LibreNMS discovery
#
# Sets up:
#   - snmpd with SNMPv2c community string
#   - NVIDIA GPU monitoring (nvidia-smi)
#   - Docker container monitoring (docker ps / docker stats)
#   - Disk, CPU, memory monitoring
#   - Firewall rule for SNMP (UDP 161)
#
# Usage:
#   sudo bash setup_snmp_monitoring.sh [OPTIONS]
#
# Options:
#   -c COMMUNITY   SNMP community string (default: public)
#   -n NETWORK     Allowed network CIDR (default: 0.0.0.0/0)
#   -l LOCATION    sysLocation (default: Server Room)
#   -C CONTACT     sysContact (default: admin@example.com)
#   -h             Show help
#
# Example:
#   sudo bash setup_snmp_monitoring.sh -c myCommunity -n 192.168.1.0/24
# ============================================================================

set -euo pipefail

# --- Defaults ---
COMMUNITY="public"
ALLOWED_NETWORK="0.0.0.0/0"
SYS_LOCATION="Server Room"
SYS_CONTACT="admin@example.com"
EXTEND_DIR="/usr/local/bin"

# --- Colors ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# --- Parse arguments ---
while getopts "c:n:l:C:h" opt; do
    case $opt in
        c) COMMUNITY="$OPTARG" ;;
        n) ALLOWED_NETWORK="$OPTARG" ;;
        l) SYS_LOCATION="$OPTARG" ;;
        C) SYS_CONTACT="$OPTARG" ;;
        h)
            head -25 "$0" | tail -20
            exit 0
            ;;
        *)
            echo "Use -h for help"
            exit 1
            ;;
    esac
done

# --- Root check ---
if [[ $EUID -ne 0 ]]; then
    log_error "This script must be run as root (sudo)"
    exit 1
fi

# --- OS check ---
if ! command -v apt-get &>/dev/null; then
    log_error "This script requires apt-get (Debian/Ubuntu)"
    exit 1
fi

echo "============================================"
echo "  SNMP Monitoring Setup for InkScriptio"
echo "============================================"
echo ""
echo "  Community:  $COMMUNITY"
echo "  Network:    $ALLOWED_NETWORK"
echo "  Location:   $SYS_LOCATION"
echo "  Contact:    $SYS_CONTACT"
echo ""

# ============================================================================
# 1. Install packages
# ============================================================================
log_info "Installing snmpd and dependencies..."
apt-get update -qq
apt-get install -y -qq snmpd snmp libsnmp-dev > /dev/null 2>&1
log_info "snmpd installed successfully"

# ============================================================================
# 2. Create extend scripts
# ============================================================================
log_info "Creating monitoring extend scripts..."

# --- Docker container list ---
cat > "${EXTEND_DIR}/snmp-docker-containers.sh" << 'SCRIPT'
#!/bin/bash
# Lists running Docker containers: name, status, image
docker ps --format '{{.Names}}|{{.Status}}|{{.Image}}' 2>/dev/null || echo "docker-not-available"
SCRIPT

# --- Docker container stats (CPU, memory) ---
cat > "${EXTEND_DIR}/snmp-docker-stats.sh" << 'SCRIPT'
#!/bin/bash
# Docker resource usage: name, CPU%, memory usage, memory limit, memory%
docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}' 2>/dev/null || echo "docker-not-available"
SCRIPT

# --- Docker container count ---
cat > "${EXTEND_DIR}/snmp-docker-count.sh" << 'SCRIPT'
#!/bin/bash
# Total running containers
running=$(docker ps -q 2>/dev/null | wc -l)
total=$(docker ps -aq 2>/dev/null | wc -l)
echo "running:${running} total:${total}"
SCRIPT

# --- Docker Compose project status ---
cat > "${EXTEND_DIR}/snmp-docker-inkscriptio.sh" << 'SCRIPT'
#!/bin/bash
# InkScriptio-specific: check each expected container
COMPOSE_DIR="/data/inkscriptio/app/InkScriptio"
EXPECTED="postgres redis web celery-local celery-summary celery-cloud celery-beat"

for svc in $EXPECTED; do
    # Match container names like inkscriptio-web-1 or InkScriptio-web-1
    container=$(docker ps --format '{{.Names}}' 2>/dev/null | grep -iE "(inkscriptio|ink)-${svc}-" | head -1)
    if [[ -n "$container" ]]; then
        status=$(docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null)
        echo "${svc}:${status}"
    else
        echo "${svc}:stopped"
    fi
done
SCRIPT

# --- NVIDIA GPU metrics ---
cat > "${EXTEND_DIR}/snmp-nvidia-gpu.sh" << 'SCRIPT'
#!/bin/bash
# NVIDIA GPU: temp, utilization, memory used/total, fan speed, power
if command -v nvidia-smi &>/dev/null; then
    nvidia-smi --query-gpu=index,name,temperature.gpu,utilization.gpu,memory.used,memory.total,fan.speed,power.draw --format=csv,noheader,nounits 2>/dev/null || echo "nvidia-smi-error"
else
    echo "nvidia-smi-not-found"
fi
SCRIPT

# --- NVIDIA GPU processes ---
cat > "${EXTEND_DIR}/snmp-nvidia-processes.sh" << 'SCRIPT'
#!/bin/bash
# GPU processes: PID, process name, memory used
if command -v nvidia-smi &>/dev/null; then
    nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader,nounits 2>/dev/null || echo "no-gpu-processes"
else
    echo "nvidia-smi-not-found"
fi
SCRIPT

# --- Set permissions ---
chmod +x "${EXTEND_DIR}"/snmp-docker-*.sh "${EXTEND_DIR}"/snmp-nvidia-*.sh
log_info "Extend scripts created in ${EXTEND_DIR}"

# ============================================================================
# 3. Add snmp user to docker group
# ============================================================================
if getent group docker &>/dev/null; then
    if ! id -nG Debian-snmp 2>/dev/null | grep -qw docker; then
        usermod -aG docker Debian-snmp
        log_info "Added Debian-snmp user to docker group"
    else
        log_info "Debian-snmp already in docker group"
    fi
else
    log_warn "Docker group not found - Docker monitoring may not work"
fi

# ============================================================================
# 4. Configure snmpd
# ============================================================================
log_info "Configuring /etc/snmp/snmpd.conf..."

# Backup original config
if [[ -f /etc/snmp/snmpd.conf ]]; then
    cp /etc/snmp/snmpd.conf "/etc/snmp/snmpd.conf.bak.$(date +%Y%m%d%H%M%S)"
    log_info "Original config backed up"
fi

cat > /etc/snmp/snmpd.conf << SNMPCONF
# ============================================================================
# snmpd.conf - Generated by setup_snmp_monitoring.sh
# $(date '+%Y-%m-%d %H:%M:%S')
# ============================================================================

# --- Access Control ---
# SNMPv2c community with network restriction
com2sec readonly  ${ALLOWED_NETWORK}  ${COMMUNITY}

group   MyROGroup  v2c  readonly
view    all        included  .1
access  MyROGroup  ""  any  noauth  exact  all  none  none

# --- System Information ---
sysLocation  ${SYS_LOCATION}
sysContact   ${SYS_CONTACT}

# --- Listen on all interfaces ---
agentaddress udp:161

# --- Disk Monitoring ---
# Alert when partition has less than 10% free
disk  /        10%
disk  /data    10%

# --- Process Monitoring ---
# Monitor critical processes
proc  dockerd
proc  ollama
proc  postgres
proc  redis-server
proc  celery

# --- Load Averages ---
# Warning thresholds: 1min, 5min, 15min
load  12  10  5

# --- Extend Scripts: Docker ---
extend  docker-containers   ${EXTEND_DIR}/snmp-docker-containers.sh
extend  docker-stats        ${EXTEND_DIR}/snmp-docker-stats.sh
extend  docker-count        ${EXTEND_DIR}/snmp-docker-count.sh
extend  docker-inkscriptio  ${EXTEND_DIR}/snmp-docker-inkscriptio.sh

# --- Extend Scripts: NVIDIA GPU ---
extend  nvidia-gpu          ${EXTEND_DIR}/snmp-nvidia-gpu.sh
extend  nvidia-gpu-procs    ${EXTEND_DIR}/snmp-nvidia-processes.sh
SNMPCONF

log_info "snmpd.conf written"

# ============================================================================
# 5. Configure snmpd defaults (listen on all interfaces)
# ============================================================================
if [[ -f /etc/default/snmpd ]]; then
    # Remove SNMPDOPTS that restrict to 127.0.0.1
    sed -i 's/^SNMPDOPTS=.*/# SNMPDOPTS modified by setup script/' /etc/default/snmpd
    log_info "Updated /etc/default/snmpd"
fi

# ============================================================================
# 6. Firewall (ufw)
# ============================================================================
if command -v ufw &>/dev/null; then
    if ufw status | grep -q "Status: active"; then
        if ! ufw status | grep -q "161/udp"; then
            if [[ "$ALLOWED_NETWORK" == "0.0.0.0/0" ]]; then
                ufw allow 161/udp comment "SNMP monitoring" > /dev/null
            else
                ufw allow from "$ALLOWED_NETWORK" to any port 161 proto udp comment "SNMP monitoring" > /dev/null
            fi
            log_info "UFW rule added for SNMP (UDP 161)"
        else
            log_info "UFW rule for SNMP already exists"
        fi
    else
        log_warn "UFW is not active - no firewall rule added"
    fi
else
    log_warn "UFW not found - configure firewall manually for UDP 161"
fi

# ============================================================================
# 7. Restart and enable snmpd
# ============================================================================
log_info "Restarting snmpd..."
systemctl restart snmpd
systemctl enable snmpd
log_info "snmpd restarted and enabled"

# ============================================================================
# 8. Verify
# ============================================================================
echo ""
echo "============================================"
echo "  Verification"
echo "============================================"

# Test SNMP locally
if snmpwalk -v2c -c "$COMMUNITY" localhost sysDescr 2>/dev/null | grep -q "Linux"; then
    log_info "SNMP responding correctly"
else
    log_warn "SNMP not responding - check configuration"
fi

# Test extend scripts
echo ""
log_info "Testing extend scripts..."

echo "  Docker containers:"
"${EXTEND_DIR}/snmp-docker-containers.sh" | sed 's/^/    /'

echo "  Docker count:"
"${EXTEND_DIR}/snmp-docker-count.sh" | sed 's/^/    /'

echo "  InkScriptio services:"
"${EXTEND_DIR}/snmp-docker-inkscriptio.sh" | sed 's/^/    /'

echo "  NVIDIA GPU:"
"${EXTEND_DIR}/snmp-nvidia-gpu.sh" | sed 's/^/    /'

# ============================================================================
# 9. LibreNMS instructions
# ============================================================================
echo ""
echo "============================================"
echo "  LibreNMS Setup"
echo "============================================"
echo ""
echo "  1. In LibreNMS, go to Devices > Add Device"
echo "  2. Hostname: $(hostname -I | awk '{print $1}')"
echo "  3. Community: ${COMMUNITY}"
echo "  4. SNMP Version: v2c"
echo ""
echo "  For extend scripts (Docker, GPU), add to LibreNMS:"
echo "    Applications > Add > select 'docker' etc."
echo ""
echo "  SNMP OIDs for custom scripts:"
echo "    docker-containers:  NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"docker-containers\""
echo "    docker-stats:       NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"docker-stats\""
echo "    docker-count:       NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"docker-count\""
echo "    docker-inkscriptio: NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"docker-inkscriptio\""
echo "    nvidia-gpu:         NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"nvidia-gpu\""
echo "    nvidia-gpu-procs:   NET-SNMP-EXTEND-MIB::nsExtendOutputFull.\"nvidia-gpu-procs\""
echo ""
echo "  Test from LibreNMS server:"
echo "    snmpwalk -v2c -c ${COMMUNITY} $(hostname -I | awk '{print $1}') .1.3.6.1.4.1.8072.1.3.2.3.1.2"
echo ""
echo "============================================"
echo "  Setup complete!"
echo "============================================"
