import socket
import threading
import json
import time
import queue
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

HOST = '127.0.0.1'
PORT = 55555


def jsend(sock: socket.socket, payload: dict):
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode('utf-8')
    sock.sendall(data)


def jrecv_lines(buffer: bytearray):
    out = []
    while True:
        nl = buffer.find(b"\n")
        if nl == -1:
            break
        line = buffer[:nl]
        del buffer[:nl + 1]
        if not line:
            continue
        try:
            out.append(json.loads(line.decode('utf-8')))
        except json.JSONDecodeError:
            pass
    return out


class UltraChatApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Ultra TCP Chat — Client')
        self.geometry('900x600')
        self.minsize(760, 480)
        self.configure(bg='#0f1226')

        self.sock = None
        self.recv_buf = bytearray()
        self.inbox = queue.Queue()
        self.nickname = None
        self.typing = False
        self.last_typing_sent = 0.0

        self._build_ui()
        self._animate_header()
        self.after(50, self._process_inbox)

    def _build_ui(self):
        self.header = tk.Canvas(self, height=72, highlightthickness=0, bg='#111')
        self.header.pack(fill='x', side='top')
        self._grad_rect = self.header.create_rectangle(0, 0, 2000, 2000, fill='#5b21b6', width=0)
        self.header_text = self.header.create_text(20, 36, anchor='w', fill='white', font=('Segoe UI', 18, 'bold'), text='Ultra TCP Chat')

        self.body = tk.Frame(self, bg='#0f1226')
        self.body.pack(fill='both', expand=True)
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_columnconfigure(1, weight=0)
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=0)

        self.chat = ScrolledText(self.body, wrap='word', font=('Segoe UI', 11), bg='#0b0e23', fg='#e5e7eb', insertbackground='white')
        self.chat.grid(row=0, column=0, sticky='nsew', padx=(16,8), pady=(16,8))
        self.chat.config(state='disabled')
        self._init_chat_tags()

        side = tk.Frame(self.body, bg='#0b0e23')
        side.grid(row=0, column=1, sticky='ns', padx=(8,16), pady=(16,8))
        tk.Label(side, text='Online', fg='#e5e7eb', bg='#0b0e23', font=('Segoe UI', 11, 'bold')).pack(anchor='w', padx=10, pady=(8,4))
        self.users = tk.Listbox(side, height=20, bg='#0b0e23', fg='#cbd5e1', highlightthickness=0, activestyle='none', selectbackground='#1f2937')
        self.users.pack(fill='both', expand=True, padx=10, pady=(0,10))

        self.typing_lbl = tk.Label(self.body, text='', fg='#a78bfa', bg='#0f1226', font=('Segoe UI', 10))
        self.typing_lbl.grid(row=1, column=0, sticky='w', padx=18)

        input_row = tk.Frame(self.body, bg='#0f1226')
        input_row.grid(row=2, column=0, columnspan=2, sticky='ew', padx=16, pady=(0,16))
        input_row.grid_columnconfigure(0, weight=1)

        self.entry = tk.Entry(input_row, font=('Segoe UI', 12), bg='#10152e', fg='#f8fafc', insertbackground='white', relief='flat')
        self.entry.grid(row=0, column=0, sticky='ew', ipady=10, padx=(0,8))
        self.entry.bind('<Return>', self._on_send)
        self.entry.bind('<KeyPress>', self._on_typing)

        self.send_btn = tk.Button(input_row, text='Send ➤', font=('Segoe UI', 12, 'bold'), bg='#7c3aed', fg='white', activebackground='#8b5cf6', activeforeground='white', relief='flat', command=self._on_send)
        self.send_btn.grid(row=0, column=1, sticky='e')
        self.send_btn.bind('<Enter>', lambda e: self.send_btn.config(bg='#8b5cf6'))
        self.send_btn.bind('<Leave>', lambda e: self.send_btn.config(bg='#7c3aed'))

        self._prompt_connect()

    def _init_chat_tags(self):
        # Different visual styles for self vs others vs system
        self.chat.tag_config('me', foreground='#c7d2fe')
        self.chat.tag_config('peer', foreground='#a7f3d0')
        self.chat.tag_config('sys', foreground='#fbbf24', font=('Segoe UI', 10, 'italic'))
        self.chat.tag_config('time', foreground='#64748b', font=('Segoe UI', 8))

    def _animate_header(self):
        import math
        t = time.time()
        r = int(128 + 127 * (0.5 + 0.5 * math.sin(t * 0.6)))
        g = int(64 + 64 * (0.5 + 0.5 * math.sin(t * 0.7 + 2)))
        b = int(180 + 75 * (0.5 + 0.5 * math.sin(t * 0.8 + 4)))
        color = f"#{r:02x}{g:02x}{b:02x}"
        self.header.itemconfig(self._grad_rect, fill=color)
        self.after(50, self._animate_header)

    def _prompt_connect(self):
        dlg = tk.Toplevel(self)
        dlg.title('Connect')
        dlg.configure(bg='#0b0e23')
        dlg.resizable(False, False)
        tk.Label(dlg, text='Nickname', fg='white', bg='#0b0e23').grid(row=0, column=0, padx=12, pady=8)
        nick_e = tk.Entry(dlg, width=24, bg='#10152e', fg='white', insertbackground='white', relief='flat')
        nick_e.grid(row=0, column=1, padx=12, pady=8)
        nick_e.focus_set()

        tk.Label(dlg, text='Server Host', fg='white', bg='#0b0e23').grid(row=1, column=0, padx=12, pady=8)
        host_e = tk.Entry(dlg, width=24, bg='#10152e', fg='white', insertbackground='white', relief='flat')
        host_e.insert(0, HOST)
        host_e.grid(row=1, column=1, padx=12, pady=8)

        tk.Label(dlg, text='Port', fg='white', bg='#0b0e23').grid(row=2, column=0, padx=12, pady=8)
        port_e = tk.Entry(dlg, width=24, bg='#10152e', fg='white', insertbackground='white', relief='flat')
        port_e.insert(0, str(PORT))
        port_e.grid(row=2, column=1, padx=12, pady=8)

        def do_connect():
            nick = nick_e.get().strip() or 'Anonymous'
            host = host_e.get().strip() or HOST
            try:
                port = int(port_e.get().strip())
            except ValueError:
                messagebox.showerror('Error', 'Port must be an integer')
                return
            dlg.destroy()
            self._connect(host, port, nick)

        tk.Button(dlg, text='Connect', command=do_connect, bg='#7c3aed', fg='white', relief='flat').grid(row=3, column=0, columnspan=2, pady=14)
        dlg.bind('<Return>', lambda e: do_connect())
        self.wait_window(dlg)

    def _connect(self, host, port, nickname):
        self.nickname = nickname[:24]
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock.connect((host, port))
        except OSError as e:
            messagebox.showerror('Connection failed', str(e))
            self.destroy()
            return
        threading.Thread(target=self._recv_loop, daemon=True).start()
        self._log_system(f'Connected to {host}:{port} as {self.nickname} ✨')

    def _recv_loop(self):
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                self.recv_buf.extend(chunk)
                for msg in jrecv_lines(self.recv_buf):
                    self.inbox.put(msg)
        except (ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.inbox.put({'type': 'system', 'text': 'Disconnected from server'})

    def _process_inbox(self):
        try:
            while True:
                msg = self.inbox.get_nowait()
                self._handle_msg(msg)
        except queue.Empty:
            pass
        if self.typing and time.time() - self.last_typing_sent > 1.5:
            self._send({'type': 'typing', 'state': 'on'})
            self.last_typing_sent = time.time()
        self.after(50, self._process_inbox)

    def _handle_msg(self, msg: dict):
        t = msg.get('ts', int(time.time()))
        if msg.get('type') == 'request_nick':
            self._send({'type': 'set_nick', 'nickname': self.nickname})
        elif msg.get('type') == 'system':
            self._log_system(msg.get('text', ''))
        elif msg.get('type') == 'chat':
            author = msg.get('from', '?')
            text = msg.get('text', '')
            tag = 'me' if author == self.nickname else 'peer'
            self._append_chat(f"{author}: ", text, tag, t)
        elif msg.get('type') == 'userlist':
            self._update_users(msg.get('users', []))
        elif msg.get('type') == 'typing':
            who = msg.get('from', '')
            state = msg.get('state')
            if who != self.nickname:
                self._show_typing(f"{who} is typing…" if state == 'on' else '')

    def _append_chat(self, prefix: str, text: str, tag: str, ts: int):
        timestamp = time.strftime('%H:%M:%S', time.localtime(ts))
        self.chat.config(state='normal')
        self.chat.insert('end', prefix, (tag,))
        self.chat.insert('end', text + '\n')
        self.chat.insert('end', f"{timestamp}\n", ('time',))
        self.chat.config(state='disabled')
        self.chat.see('end')
        self._pulse_header()

    def _log_system(self, text: str):
        self.chat.config(state='normal')
        self.chat.insert('end', f"★ {text}\n", ('sys',))
        self.chat.config(state='disabled')
        self.chat.see('end')

    def _update_users(self, users):
        self.users.delete(0, 'end')
        for u in users:
            self.users.insert('end', u)

    def _show_typing(self, text):
        self.typing_lbl.config(text=text)
        if text:
            self._animate_typing()

    def _animate_typing(self):
        base = self.typing_lbl.cget('text').rstrip('.…')
        if not base:
            return
        dots = int(time.time() * 2) % 4
        self.typing_lbl.config(text=base + '.' * dots)
        self.after(250, self._animate_typing)

    def _pulse_header(self):
        for scale in (1.00, 1.03, 1.06, 1.03, 1.00):
            self.header.scale(self._grad_rect, 0, 0, scale, 1.0)
            self.update_idletasks()
            time.sleep(0.005)

    def _on_send(self, event=None):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, 'end')
        self.typing = False
        self._send({'type': 'typing', 'state': 'off'})
        self._send({'type': 'chat', 'text': text, 'ts': int(time.time())})

    def _on_typing(self, event=None):
        self.typing = True
        now = time.time()
        if now - self.last_typing_sent > 1.5:
            self._send({'type': 'typing', 'state': 'on'})
            self.last_typing_sent = now

    def _send(self, payload: dict):
        try:
            if self.sock:
                jsend(self.sock, payload)
        except OSError:
            for dx in (6, -12, 8, -4, 2, 0):
                self.geometry(f"+{self.winfo_x()+dx}+{self.winfo_y()}")
                self.update_idletasks()
                time.sleep(0.01)
            messagebox.showerror('Network', 'Connection lost')


if __name__ == '__main__':
    app = UltraChatApp()
    app.mainloop()
