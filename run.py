"""Start the app: python run.py  (start.bat / start.sh do the setup first)."""
import socket
import sys
import threading
import webbrowser

import uvicorn

from backend.config import settings

LOOPBACK = {'127.0.0.1', 'localhost', '::1'}


def _sockets(host, port):
    """On this computer only: listen on both 127.0.0.1 and ::1, so the page loads however the browser resolves
    "localhost". ::1 is best effort — a machine with IPv6 switched off still works on 127.0.0.1."""
    if host not in LOOPBACK:
        return None
    out = []
    for fam, addr in ((socket.AF_INET, '127.0.0.1'), (socket.AF_INET6, '::1')):
        s = socket.socket(fam, socket.SOCK_STREAM)
        try:
            if fam == socket.AF_INET6:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            if sys.platform != 'win32':
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((addr, port))
            s.listen(2048)
            s.set_inheritable(True)
            out.append(s)
        except OSError:
            s.close()
            if fam == socket.AF_INET:
                raise
    return out


def _busy(port):
    for addr in ('127.0.0.1', '::1'):
        try:
            with socket.create_connection((addr, port), timeout=0.5):
                return True
        except OSError:
            pass
    return False


if __name__ == '__main__':
    host = '127.0.0.1' if settings.host in LOOPBACK else settings.host
    url = f'http://{host}:{settings.port}/'
    if _busy(settings.port):                        # never open the browser on someone else's server
        sys.exit(f'\n  المنفذ {settings.port} مستخدم من برنامج آخر (أو المنصة شغالة بالفعل في نافذة تانية). اقفلها أو غيّر PORT في ملف .env ثم أعد التشغيل.\n')
    print(f'\n  منصة المناقصات تعمل على: {url}\n  الوكلاء: {"مفعّلون (" + settings.model + ")" if settings.ai_enabled else "معطلون — ضع OPENAI_API_KEY في ملف .env ثم أعد التشغيل"}\n  سيب النافذة دي مفتوحة طول ما بتستخدم المنصة. للإيقاف: Ctrl+C\n')
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    socks = _sockets(settings.host, settings.port)
    config = uvicorn.Config('backend.main:app', host=settings.host, port=settings.port, log_level='warning')
    if socks:
        uvicorn.Server(config).run(sockets=socks)
    else:
        uvicorn.Server(config).run()
