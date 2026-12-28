"""Loopback-published TCP relay. Only its frontend interface accepts connections."""

import fcntl
import ipaddress
import select
import socket
import socketserver
import struct
import sys
import threading
from contextlib import ExitStack

ROUTES = {8080: ("api", 8000), 8081: ("host-page", 8000)}
IDLE_SECONDS = 45


def interface_ipv4(name, operation=0x8915):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        request = struct.pack("256s", name)
        return socket.inet_ntoa(fcntl.ioctl(sock.fileno(), operation, request)[20:24])


def connect_private(target, address, network):
    for *_, endpoint in socket.getaddrinfo(*target, socket.AF_INET, socket.SOCK_STREAM):
        if ipaddress.IPv4Address(endpoint[0]) in network:
            return socket.create_connection(
                endpoint, timeout=3, source_address=(address, 0)
            )
    raise OSError("Demo upstream absent from the private network.")


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with connect_private(
                self.server.target,
                self.server.private_address,
                self.server.private_network,
            ) as upstream:
                client = self.request
                client.settimeout(IDLE_SECONDS)
                upstream.settimeout(IDLE_SECONDS)
                peers = {client: upstream, upstream: client}
                while peers:
                    readable, _, _ = select.select(list(peers), [], [], IDLE_SECONDS)
                    if not readable:
                        return
                    for source in readable:
                        target = peers[source]
                        data = source.recv(65536)
                        if data:
                            target.sendall(data)
                        else:
                            del peers[source]
                            target.shutdown(socket.SHUT_WR)
        except OSError:
            # Neither request data nor upstream diagnostics leave the relay.
            return


class Frontend(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, address, target, private_address, private_network):
        self.target = target
        self.private_address = private_address
        self.private_network = private_network
        self.connections = threading.BoundedSemaphore(64)
        super().__init__(address, Relay)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()

    def handle_error(self, request, client_address):
        pass


def main():
    # Compose names these interfaces explicitly to keep listeners off the backend.
    address = interface_ipv4(b"eth0")
    private = interface_ipv4(b"eth1")
    mask = interface_ipv4(b"eth1", 0x891B)
    network = ipaddress.IPv4Network((private, mask), strict=False)
    with ExitStack() as stack:
        servers = [
            stack.enter_context(Frontend((address, port), target, private, network))
            for port, target in ROUTES.items()
        ]
        threading.Thread(target=servers[0].serve_forever, daemon=True).start()
        servers[1].serve_forever()


if __name__ == "__main__":
    if sys.argv[1:] == ["--health"]:
        for port in ROUTES:
            with socket.create_connection((interface_ipv4(b"eth0"), port), timeout=2):
                pass
    else:
        main()
