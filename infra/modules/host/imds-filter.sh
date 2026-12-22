#!/bin/sh
set -eu

# Pre-create the user chain before Docker starts or restores containers.
# Docker must use its iptables backend; IPv6 metadata is disabled.
iptables -w -N DOCKER-USER 2>/dev/null || iptables -w -L DOCKER-USER >/dev/null
iptables -w -N CLARUS_IMDS 2>/dev/null || iptables -w -L CLARUS_IMDS >/dev/null

# Install the deny before allowing the dedicated future AWS bridge.
iptables -w -C CLARUS_IMDS -j DROP 2>/dev/null ||
  iptables -w -A CLARUS_IMDS -j DROP
iptables -w -C CLARUS_IMDS -i br-clarus-aws -j RETURN 2>/dev/null ||
  iptables -w -I CLARUS_IMDS 1 -i br-clarus-aws -j RETURN
iptables -w -C DOCKER-USER -d 169.254.169.254/32 -j CLARUS_IMDS 2>/dev/null ||
  iptables -w -I DOCKER-USER 1 -d 169.254.169.254/32 -j CLARUS_IMDS
