"""Pass Chromium's loopback SOCKS connections to an optional host Unix socket."""
import os
import select
import socket
import socketserver
import threading
from contextlib import contextmanager


class UnixProxyHandler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with socket.socket(socket.AF_UNIX) as upstream:
                upstream.settimeout(30)
                self.request.settimeout(30)
                upstream.connect(self.server.socket_path)
                peers = {self.request: upstream, upstream: self.request}
                while peers:
                    readable, _, _ = select.select(list(peers), [], [], 30)
                    if not readable:
                        return
                    for source in readable:
                        destination = peers[source]
                        data = source.recv(65536)
                        if data:
                            destination.sendall(data)
                        else:
                            destination.shutdown(socket.SHUT_WR)
                            del peers[source]
        except OSError:
            return


@contextmanager
def proxy_url():
    socket_path = os.environ.get("LF_PROXY_SOCKET")
    if not socket_path:
        yield os.environ.get("LF_PROXY", "")
        return

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), UnixProxyHandler) as relay:
        relay.socket_path = socket_path
        relay.daemon_threads = True
        thread = threading.Thread(target=relay.serve_forever)
        thread.start()
        try:
            yield f"socks5://127.0.0.1:{relay.server_address[1]}"
        finally:
            relay.shutdown()
            thread.join()
