"""SP-16/Q5b: Reverse-Proxy-Header (NPM) nur von vertrauenswürdigen Proxys übernehmen.

Ersetzt uvicorns ProxyHeadersMiddleware, weil die Liste zur Laufzeit aus den Admin-Einstellungen kommt (ohne
Neustart). Von einem vertrauenswürdigen Proxy werden X-Forwarded-For (letzte Adresse = echte Client-IP aus Sicht
des Proxys) und X-Forwarded-Proto (http/https -> Secure-Cookie) übernommen. Kommen solche Header von einer NICHT
eingetragenen IP, wird sie in ``seen_untrusted`` vermerkt, damit die Einstellungsseite sie zum Eintragen anbietet.
"""
from __future__ import annotations

import time
from collections.abc import Callable


class ProxyHeaders:
    def __init__(self, app, trusted: Callable[[], set[str]], seen_untrusted: dict[str, float]):
        self.app, self.trusted = app, trusted
        self.seen_untrusted = seen_untrusted  # IP -> zuletzt gesehen (von außen lesbar, Einstellungsseite)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and scope.get("client"):
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
            fwd_for, fwd_proto = headers.get("x-forwarded-for"), headers.get("x-forwarded-proto")
            peer = scope["client"][0]
            if fwd_for or fwd_proto:
                if peer in self.trusted():
                    scope = dict(scope)
                    if fwd_for:
                        scope["client"] = (fwd_for.split(",")[-1].strip(), 0)
                    if fwd_proto in ("http", "https"):
                        scope["scheme"] = fwd_proto if scope["type"] == "http" else ("wss" if fwd_proto == "https" else "ws")
                elif len(self.seen_untrusted) < 50 or peer in self.seen_untrusted:
                    self.seen_untrusted[peer] = time.time()
        await self.app(scope, receive, send)
