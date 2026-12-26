"""SP-43: Verbindungen zu Export-Zielen – lokaler Ordner, Windows-Freigabe (SMB), SFTP, WebDAV, Webhook.

Jede Klasse kapselt genau ein Protokoll: ``put(name, data)``, ``delete(name)``, ``test() -> str`` (Beschreibung des
Erfolgs) bzw. beim Webhook ``send(event, payload)``. Keine DB, keine Geschäftslogik (die steckt in targets.py).
Dateinamen sind flach (kein Pfad) und vorher bereinigt (output_presets.filename) – zusätzlich hier geprüft.

Sicherheit:
- SFTP: Server-Schlüssel wird beim Test gemerkt (Fingerabdruck, Trust on first use) und danach erzwungen.
- WebDAV/Webhook: TLS-Zertifikate werden geprüft (httpx-Standard). Webhook-Aufrufe sind mit HMAC-SHA256 signiert.
- Zugangsdaten kommen entschlüsselt nur in den Speicher dieser Objekte, nie in Logs/Fehlermeldungen.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import posixpath
import re
from pathlib import Path

TIMEOUT = 20


class ConnectorError(Exception):
    pass


def _safe(name: str) -> str:
    if not name or "/" in name or "\\" in name or name in (".", "..") or not re.fullmatch(r"[\w.\- ]+", name):
        raise ConnectorError(f"Ungültiger Dateiname: {name!r}")
    return name


class LocalConnector:
    """Ordner auf dem Server (z. B. eingebundene Freigabe)."""

    def __init__(self, path: str):
        self.dir = Path(path)

    def test(self) -> str:
        if not self.dir.is_dir():
            raise ConnectorError(f"Ordner existiert nicht: {self.dir}")
        probe = self.dir / ".portrait-studio-test"
        try:
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as exc:
            raise ConnectorError(f"Kein Schreibrecht: {exc}") from exc
        return f"Ordner {self.dir} beschreibbar"

    def put(self, name: str, data: bytes) -> None:
        tmp = self.dir / f".{_safe(name)}.tmp"
        tmp.write_bytes(data)
        os.replace(tmp, self.dir / name)  # atomar: Leser sehen nie halbe Dateien

    def delete(self, name: str) -> None:
        (self.dir / _safe(name)).unlink(missing_ok=True)


class WebDavConnector:
    def __init__(self, url: str, username: str, password: str):
        self.base = url.rstrip("/") + "/"
        self.auth = (username, password) if username else None

    def _client(self):
        import httpx
        return httpx.Client(timeout=TIMEOUT, auth=self.auth)

    def test(self) -> str:
        with self._client() as c:
            r = c.request("PROPFIND", self.base, headers={"Depth": "0"})
            if r.status_code not in (200, 207):
                raise ConnectorError(f"WebDAV antwortet mit {r.status_code}")
        return "WebDAV-Ordner erreichbar"

    def put(self, name: str, data: bytes) -> None:
        with self._client() as c:
            r = c.put(self.base + _safe(name), content=data)
            if r.status_code not in (200, 201, 204):
                raise ConnectorError(f"WebDAV PUT {r.status_code}")

    def delete(self, name: str) -> None:
        with self._client() as c:
            r = c.delete(self.base + _safe(name))
            if r.status_code not in (200, 204, 404):
                raise ConnectorError(f"WebDAV DELETE {r.status_code}")


def _fingerprint(key) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


class SftpConnector:
    def __init__(self, host: str, port: int, username: str, password: str, path: str, hostkey: str = ""):
        self.host, self.port, self.user, self.pw = host, port or 22, username, password
        self.path, self.hostkey = path or ".", hostkey

    def _connect(self, accept_new: bool = False):
        import paramiko
        try:
            transport = paramiko.Transport((self.host, self.port))
            transport.banner_timeout = TIMEOUT
            transport.start_client(timeout=TIMEOUT)
            fp = _fingerprint(transport.get_remote_server_key())
            if self.hostkey and fp != self.hostkey:
                transport.close()
                raise ConnectorError(f"Server-Schlüssel hat sich geändert ({fp}) – Ziel neu prüfen, falls gewollt.")
            if not self.hostkey and not accept_new:
                transport.close()
                raise ConnectorError("Server-Schlüssel unbekannt – bitte zuerst 'Verbindung prüfen'.")
            transport.auth_password(self.user, self.pw)
            return transport, paramiko.SFTPClient.from_transport(transport), fp
        except ConnectorError:
            raise
        except Exception as exc:  # noqa: BLE001 – Netz/Auth: verständliche Meldung ohne Passwort
            raise ConnectorError(f"SFTP-Verbindung fehlgeschlagen: {exc}") from exc

    def test(self) -> str:
        transport, sftp, fp = self._connect(accept_new=True)
        try:
            sftp.stat(self.path)
            self.hostkey = fp
            return f"SFTP ok, Server-Schlüssel {fp}"
        except OSError as exc:
            raise ConnectorError(f"Pfad nicht gefunden: {self.path}") from exc
        finally:
            transport.close()

    def put(self, name: str, data: bytes) -> None:
        import io
        transport, sftp, _ = self._connect()
        try:
            target = posixpath.join(self.path, _safe(name))
            tmp = posixpath.join(self.path, f".{name}.tmp")
            sftp.putfo(io.BytesIO(data), tmp)
            try:
                sftp.posix_rename(tmp, target)
            except OSError:
                try:
                    sftp.remove(target)
                except OSError:
                    pass
                sftp.rename(tmp, target)
        finally:
            transport.close()

    def delete(self, name: str) -> None:
        transport, sftp, _ = self._connect()
        try:
            sftp.remove(posixpath.join(self.path, _safe(name)))
        except FileNotFoundError:
            pass
        finally:
            transport.close()


class SmbConnector:
    """Windows-Freigabe: \\\\host\\share\\pfad (SMB 2/3, verschlüsselt wenn der Server es anbietet)."""

    def __init__(self, host: str, share: str, path: str, username: str, password: str, port: int = 445):
        self.host, self.share, self.path = host, share.strip("\\/"), path.strip("\\/")
        self.user, self.pw, self.port = username, password, port or 445

    def _unc(self, name: str = "") -> str:
        parts = [f"\\\\{self.host}", self.share] + ([self.path] if self.path else []) + ([name] if name else [])
        return "\\".join(parts)

    def _session(self):
        import smbclient
        try:
            smbclient.register_session(self.host, username=self.user, password=self.pw, port=self.port,
                                       connection_timeout=TIMEOUT)
        except Exception as exc:  # noqa: BLE001
            raise ConnectorError(f"SMB-Anmeldung fehlgeschlagen: {exc}") from exc
        return smbclient

    def test(self) -> str:
        smb = self._session()
        try:
            smb.listdir(self._unc())
        except Exception as exc:  # noqa: BLE001
            raise ConnectorError(f"Freigabe/Pfad nicht erreichbar: {exc}") from exc
        return f"Freigabe {self._unc()} erreichbar"

    def put(self, name: str, data: bytes) -> None:
        smb = self._session()
        try:
            with smb.open_file(self._unc(_safe(name)), mode="wb") as f:
                f.write(data)
        except Exception as exc:  # noqa: BLE001
            raise ConnectorError(f"SMB schreiben fehlgeschlagen: {exc}") from exc

    def delete(self, name: str) -> None:
        smb = self._session()
        try:
            smb.remove(self._unc(_safe(name)))
        except FileNotFoundError:
            pass
        except Exception as exc:  # noqa: BLE001
            if "STATUS_OBJECT_NAME_NOT_FOUND" not in str(exc):
                raise ConnectorError(f"SMB löschen fehlgeschlagen: {exc}") from exc


class WebhookConnector:
    """POST JSON an eine URL; Header X-Portrait-Event + X-Portrait-Signature: sha256=<HMAC(secret, body)>."""

    def __init__(self, url: str, secret: str):
        self.url, self.secret = url, secret

    @staticmethod
    def sign(secret: str, body: bytes) -> str:
        return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def send(self, event: str, payload: dict) -> None:
        import httpx
        body = json.dumps({"event": event, **payload}, ensure_ascii=False).encode()
        # User-Agent bleibt technisch ohne Leerzeichen (Q27)
        headers = {"Content-Type": "application/json", "X-Portrait-Event": event,
                   "X-Portrait-Signature": self.sign(self.secret, body), "User-Agent": "Portrait-Studio"}
        try:
            r = httpx.post(self.url, content=body, headers=headers, timeout=TIMEOUT)
        except Exception as exc:  # noqa: BLE001
            raise ConnectorError(f"Webhook nicht erreichbar: {exc}") from exc
        if r.status_code >= 300:
            raise ConnectorError(f"Webhook antwortet mit {r.status_code}")

    def test(self) -> str:
        self.send("ping", {"message": "Portrait Studio Verbindungstest"})
        return "Webhook ok"
