import socket
import threading
import sys

def forward(src_sock, dst_sock):
    try:
        while True:
            data = src_sock.recv(8192)
            if not data:
                break
            dst_sock.sendall(data)
    except Exception:
        pass
    finally:
        try:
            src_sock.close()
        except Exception:
            pass
        try:
            dst_sock.close()
        except Exception:
            pass

def handle_client(client_sock, target_host, target_port):
    try:
        remote_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        remote_sock.connect((target_host, target_port))
        t1 = threading.Thread(target=forward, args=(client_sock, remote_sock), daemon=True)
        t2 = threading.Thread(target=forward, args=(remote_sock, client_sock), daemon=True)
        t1.start()
        t2.start()
    except Exception:
        try:
            client_sock.close()
        except Exception:
            pass

def main():
    listen_port = int(sys.argv[1]) if len(sys.argv) > 1 else 30081
    target_port = int(sys.argv[2]) if len(sys.argv) > 2 else 30081
    target_host = sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1"

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", listen_port))
    server.listen(128)
    print(f"Proxy active: 0.0.0.0:{listen_port} -> {target_host}:{target_port}")

    while True:
        try:
            client, _ = server.accept()
            threading.Thread(target=handle_client, args=(client, target_host, target_port), daemon=True).start()
        except KeyboardInterrupt:
            break
        except Exception:
            pass

if __name__ == "__main__":
    main()
