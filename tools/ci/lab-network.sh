#!/bin/bash
# lab-network.sh <command...>: run the laboratory in its own network namespace.
#
# Some hosted runners hold 127.0.0.2:443 from boot (actions/runner-images#15496),
# which prevents the shipped ingress from binding 0.0.0.0:443. Docker and the
# laboratory move to a private network instead of changing the published ports or
# the runner's process. Only the network is private: containerd stays on the host
# and must see the mounts made by Docker, so NetworkNamespacePath= cannot be used.
set -euo pipefail
name=clarus-lab
installed=/usr/local/sbin/clarus-lab-network
enter=(/usr/bin/nsenter "--net=/run/netns/$name")

create() {
    ip netns add "$name"
    ip link add lab-host type veth peer name lab-guest netns "$name"
    ip addr add 10.213.0.1/30 dev lab-host
    ip link set lab-host up
    "${enter[@]}" ip link set lo up
    "${enter[@]}" ip addr add 10.213.0.2/30 dev lab-guest
    "${enter[@]}" ip link set lab-guest up
    "${enter[@]}" ip route add default via 10.213.0.1
    sysctl -qw net.ipv4.ip_forward=1
    iptables -I FORWARD -i lab-host -j ACCEPT
    iptables -I FORWARD -o lab-host -j ACCEPT
    iptables -t nat -A POSTROUTING -s 10.213.0.0/30 -j MASQUERADE

    # A resolver on the host's loopback is unreachable from another network. Use
    # the servers behind it, which Docker already gives to every container.
    if grep -qE '^nameserver[[:space:]]+(127\.|::1)' /etc/resolv.conf; then
        servers=$(grep -shE '^nameserver[[:space:]]+[0-9.]+$' /run/systemd/resolve/resolv.conf |
            grep -vE '[[:space:]]127\.' || true)
        if [[ -z $servers ]]; then
            echo "laboratory network: no DNS server beyond the host's loopback" >&2
            exit 1
        fi
        [[ ! -L /etc/resolv.conf ]] || rm /etc/resolv.conf
        printf '%s\n' "$servers" > /etc/resolv.conf
    fi
}

if [[ ${1:?expected a command} == create ]]; then
    create
    exit 0
fi
if [[ ! -e /run/netns/$name ]]; then
    echo "laboratory network: host listeners on 80/443: $(ss -H -ltnp 'sport = :80 or sport = :443' | tr -s ' ')"
    install -m 0755 "$0" "$installed"
    fragment=$(systemctl show -p FragmentPath --value docker.service)
    daemon=$(sed -n 's/^ExecStart=//p' "$fragment")
    [[ $daemon == /* && $daemon != *$'\n'* ]]
    # A unit, so that the network also exists before Docker after a host restart.
    cat > /etc/systemd/system/clarus-lab-network.service <<UNIT
[Unit]
Description=Private network of the Clarus laboratory
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$installed create
UNIT
    mkdir -p /etc/systemd/system/docker.service.d
    cat > /etc/systemd/system/docker.service.d/lab-network.conf <<UNIT
[Unit]
Requires=clarus-lab-network.service
After=clarus-lab-network.service
[Service]
ExecStart=
ExecStart=${enter[*]} $daemon
UNIT
    systemctl daemon-reload
    # This start must not count towards the limit of 3 in 60 s.
    systemctl reset-failed docker.service
    if ! systemctl restart docker.service; then
        systemctl status --no-pager clarus-lab-network.service docker.service >&2 || true
        journalctl -u clarus-lab-network.service -u docker.service -o short-iso --no-pager -n 40 >&2 || true
        exit 1
    fi
fi
exec "${enter[@]}" "$@"
