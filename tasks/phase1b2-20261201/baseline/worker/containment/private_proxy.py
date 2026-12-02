"""Private-namespace loopback bridge to the two-origin Unix socket."""
import collections, errno, hashlib, json, os, pathlib, queue, selectors, socket, ssl, subprocess, threading, time
from pathlib import Path

def need(ok, msg):
    if not ok: raise RuntimeError(msg)

slots=threading.BoundedSemaphore(8)

def bridge(client):
    try:
        with client, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as gate:
            gate.connect('/transport/gate')
            client.settimeout(8)
            gate.settimeout(8)
            with selectors.DefaultSelector() as sel:
                sel.register(client,selectors.EVENT_READ,gate)
                sel.register(gate,selectors.EVENT_READ,client)
                while True:
                    ready=sel.select(35)
                    if not ready:return
                    for key,_ in ready:
                        data=key.fileobj.recv(16384)
                        if not data:return
                        key.data.sendall(data)
    except OSError: pass
    finally: slots.release()

proxy=socket.socket()
proxy.bind(('127.0.0.1',0))
proxy.listen(8)
port=proxy.getsockname()[1]
def serve():
    while True:
        c,_=proxy.accept()
        if not slots.acquire(False):
            c.close()
            continue
        threading.Thread(target=bridge,args=(c,),daemon=True).start()
threading.Thread(target=serve,daemon=True).start()
for key in ('https_proxy','HTTPS_PROXY','http_proxy','HTTP_PROXY','all_proxy','ALL_PROXY'):
    os.environ[key]='http://127.0.0.1:'+str(port)
os.environ['no_proxy']=os.environ['NO_PROXY']='localhost,127.0.0.1,::1'
ca='/etc/ssl/certs/ca-certificates.crt'
os.environ['SSL_CERT_FILE']=ca

