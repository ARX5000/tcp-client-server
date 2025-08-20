import threading
import socket
import json
import time
from typing import List, Dict

HOST = '127.0.0.1'
PORT = 55555

def jsend(sock: socket.socket, payload: Dict):
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode('utf-8')
    sock.sendall(data)

def jrecv_lines(buffer: bytearray) -> List[Dict]:
    messages = []
    while True:
        nl = buffer.find(b"\n")
        if nl == -1:
            break
        line = buffer[:nl]
        del buffer[:nl + 1]
        if not line:
            continue
        try:
            messages.append(json.loads(line.decode('utf-8')))
        except json.JSONDecodeError:
            continue
    return messages

server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server_socket.bind((HOST, PORT))
server_socket.listen()

clients: List[socket.socket] = []
nicknames: Dict[socket.socket, str] = {}
recv_buffers: Dict[socket.socket, bytearray] = {}
lock = threading.RLock()

def timestamp():
    return int(time.time())

def broadcast(payload: Dict, exclude: socket.socket | None = None):
    with lock:
        dead = []
        for c in clients:
            if exclude is not None and c is exclude:
                continue
            try:
                jsend(c, payload)
            except OSError:
                dead.append(c)
        for d in dead:
            safe_remove(d)

def send_userlist():
    with lock:
        users = list(nicknames.values())
    broadcast({
        'type': 'userlist',
        'users': users,
        'ts': timestamp()
    })

def safe_remove(client: socket.socket):
    with lock:
        if client in clients:
            clients.remove(client)
        name = nicknames.pop(client, None)
        recv_buffers.pop(client, None)
    try:
        client.close()
    finally:
        if name:
            broadcast({'type': 'system', 'text': f'{name} left the chat', 'ts': timestamp()})
            send_userlist()

def handle_client(client: socket.socket, addr):
    buf = recv_buffers[client]
    jsend(client, {'type': 'request_nick'})
    try:
        while True:
            chunk = client.recv(4096)
            if not chunk:
                break
            buf.extend(chunk)
            for msg in jrecv_lines(buf):
                mtype = msg.get('type')
                if mtype == 'set_nick':
                    name = (msg.get('nickname') or 'Anonymous')[:24]
                    with lock:
                        nicknames[client] = name
                    jsend(client, {'type': 'system', 'text': f'Welcome, {name}!', 'ts': timestamp()})
                    broadcast({'type': 'system', 'text': f'{name} joined the chat', 'ts': timestamp()}, exclude=client)
                    send_userlist()
                elif mtype == 'chat':
                    name = nicknames.get(client, 'Anonymous')
                    text = str(msg.get('text', ''))
                    broadcast({'type': 'chat', 'from': name, 'text': text, 'ts': timestamp()})
                elif mtype == 'typing':
                    name = nicknames.get(client, 'Anonymous')
                    state = 'on' if msg.get('state') == 'on' else 'off'
                    broadcast({'type': 'typing', 'from': name, 'state': state, 'ts': timestamp()}, exclude=client)
                elif mtype == 'ping':
                    jsend(client, {'type': 'pong', 'ts': timestamp()})
    except (ConnectionResetError, ConnectionAbortedError, OSError):
        pass
    finally:
        safe_remove(client)
        print(f"[-] Disconnected {addr}")

def accept_loop():
    print(f"[+] Ultra TCP Chat Server running on {HOST}:{PORT} …")
    try:
        while True:
            client, address = server_socket.accept()
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with lock:
                clients.append(client)
                recv_buffers[client] = bytearray()
            print(f"[+] Connected {address}")
            threading.Thread(target=handle_client, args=(client, address), daemon=True).start()
    except KeyboardInterrupt:
        print("\n[!] Shutting down …")
    finally:
        with lock:
            for c in list(clients):
                try:
                    jsend(c, {'type': 'system', 'text': 'Server shutting down', 'ts': timestamp()})
                except OSError:
                    pass
                try:
                    c.close()
                except OSError:
                    pass
        server_socket.close()

if __name__ == '__main__':
    accept_loop()
