"""Per-run AF_UNIX gate. Exactly two TLS origins on port 443. No TLS termination."""
from collections import deque
import ipaddress
import json
import subprocess
import re
import os
import socket
import struct
import threading
import selectors
import time

ORIGINS = {b'auth.openai.com:443', b'chatgpt.com:443'}

def require(ok):
    if not ok:
        raise ValueError('policy')

def exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size-len(data))
        if not part:
            raise EOFError()
        data.extend(part)
    return bytes(data)

class AuthorityDenied(ValueError):
    def __init__(self, authority):
        # Only store a DNS hostname and port. Do not retain URLs, headers or userinfo.
        super().__init__('authority')
        self.target = authority.decode() if re.fullmatch(rb'[a-zA-Z0-9.-]{1,200}:[0-9]{1,5}',authority) else None

def connect_authority(sock):
    header = bytearray()
    while not header.endswith(b'\r\n\r\n'):
        require(len(header) < 2048)
        header.extend(exact(sock, 1))
    line, *fields = bytes(header[:-4]).split(b'\r\n')
    method, authority, proto = line.split(b' ')
    if method == b'CONNECT' and authority not in ORIGINS:
        raise AuthorityDenied(authority)
    require(method == b'CONNECT' and authority in ORIGINS and proto in (b'HTTP/1.0', b'HTTP/1.1'))
    seen = set()
    for field in fields:
        name, val = field.split(b':', 1)
        name = name.lower()
        require(name in (b'host', b'user-agent', b'proxy-connection', b'connection') and name not in seen)
        seen.add(name)
        if name == b'host':
            require(val.strip() == authority)
    require(proto == b'HTTP/1.0' or b'host' in seen)
    return authority[:-4]

class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, count):
        require(count <= len(self.data)-self.pos)
        start = self.pos
        self.pos += count
        return self.data[start:self.pos].tobytes()

    def vector(self, width):
        return self.take(int.from_bytes(self.take(width), 'big'))

    def done(self):
        return self.pos == len(self.data)

def approved_hello(sock, host):
    records, msg = bytearray(), bytearray()
    while len(msg)<4 or len(msg)<4+int.from_bytes(msg[1:4], 'big'):
        hdr = exact(sock, 5)
        count = int.from_bytes(hdr[3:], 'big')
        require(hdr[0]==22 and hdr[1]==3 and hdr[2] in (1,2,3) and 0<count<=16384 and len(records)+count+5<=65536)
        part=exact(sock,count)
        msg.extend(part)
        records.extend(hdr+part)
        require(msg[0]==1)
    top=Reader(msg)
    require(top.take(1)==b'\x01')
    client=Reader(top.vector(3))
    require(top.done())
    require(client.take(2)==b'\x03\x03')
    client.take(32)
    client.vector(1)
    client.vector(2)
    client.vector(1)
    exts=Reader(client.vector(2))
    require(client.done())
    seen=set()
    while not exts.done():
        kind=int.from_bytes(exts.take(2),'big')
        value=exts.vector(2)
        require(kind not in seen and kind not in (0xfe0d,0xffce,42))
        seen.add(kind)
        if kind==0:
            names=Reader(value)
            entry=Reader(names.vector(2))
            require(names.done() and entry.take(1)==b'\x00' and entry.vector(2)==host and entry.done())
    require(0 in seen)
    return bytes(records)

def public_ipv4(addr):
    ip=ipaddress.IPv4Address(addr)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local)

def default_path(addr):
    def routes(*args):
        raw=subprocess.check_output(['/usr/sbin/ip','-j','-4','route',*args],cwd='/',env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},stderr=subprocess.DEVNULL,timeout=3)
        return json.loads(raw)
    default=routes('show','default')
    selected=routes('get',addr)
    require(len(default)==len(selected)==1)
    route=selected[0]
    require(route.get('type','unicast')=='unicast' and route.get('dst')==addr)
    require(bool(default[0].get('gateway')) and (route.get('dev'),route.get('gateway'))==(default[0].get('dev'),default[0].get('gateway')))

class OriginGate:
    def __init__(self, path):
        self.listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.listener.bind(str(path))
        os.chmod(path,0o600)
        self.listener.listen(8)
        self.listener.settimeout(.2)
        self.closed=threading.Event()
        self.slots=threading.BoundedSemaphore(8)
        self.events=deque(maxlen=32)
        self.thread=threading.Thread(target=self.serve,daemon=True)
        self.thread.start()

    def serve(self):
        while not self.closed.is_set():
            try: client,_=self.listener.accept()
            except TimeoutError: continue
            except OSError: return
            if not self.slots.acquire(False):
                client.close()
                continue
            threading.Thread(target=self.session,args=(client,),daemon=True).start()

    def session(self, client):
        stage='identity'
        host=b''
        try:
            with client:
                client.settimeout(5)
                _,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                require(uid==os.getuid())
                stage='authority'
                try: host=connect_authority(client)
                except (ValueError,EOFError) as err:
                    if isinstance(err,AuthorityDenied):
                        self.events.append({'result':'authority_denied'})
                    client.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
                    raise ValueError('authority')
                client.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                stage='hello'
                hello=approved_hello(client,host)
                stage='dns'
                addresses={row[4][0] for row in socket.getaddrinfo(host.decode(),443,socket.AF_INET,socket.SOCK_STREAM)}
                require(addresses and all(public_ipv4(addr) for addr in addresses))
                for addr in addresses: default_path(addr)
                stage='upstream'
                for addr in sorted(addresses):
                    upstream=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
                    try:
                        upstream.settimeout(4)
                        upstream.connect((addr,443))
                        break
                    except OSError:
                        upstream.close()
                else: raise OSError('origin unavailable')
                with upstream:
                    upstream.sendall(hello)
                    self.events.append({'origin':host.decode(),'result':'approved_tls'})
                    stage='relay'
                    deadline=time.monotonic()+300
                    with selectors.DefaultSelector() as sel:
                        sel.register(client,selectors.EVENT_READ,upstream)
                        sel.register(upstream,selectors.EVENT_READ,client)
                        while time.monotonic()<deadline:
                            ready=sel.select(min(30,max(0,deadline-time.monotonic())))
                            if not ready: break
                            for key,_ in ready:
                                data=key.fileobj.recv(16384)
                                if not data: return
                                key.data.sendall(data)
        except (OSError,ValueError,EOFError,subprocess.SubprocessError):
            if stage in ('authority','hello','identity','dns','upstream'):
                self.events.append({'stage':stage,'origin':host.decode() or None,'result':'denied_or_failed'})
        finally:
            self.slots.release()

    def close(self):
        self.closed.set()
        self.listener.close()
        self.thread.join(1)

