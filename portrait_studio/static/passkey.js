// Passkeys (WebAuthn) im Browser – gemeinsam für Anmeldeseite und Profil.
//
// Der Server liefert die Optionen als JSON (Binärfelder base64url, Format der WebAuthn-Spezifikation „JSON
// serialization“). Hier werden sie in ArrayBuffer umgewandelt, navigator.credentials.create()/get() aufgerufen und
// die Antwort wieder als JSON zurückgegeben. Neuere Browser können das selbst (parse…FromJSON / toJSON) – der
// Rückfall von Hand deckt ältere Safari/Firefox ab.
//
// Passkeys brauchen einen sicheren Kontext (HTTPS oder localhost); über http://<IP> sind sie nicht verfügbar.
(function () {
  const b64uToBuf = (s) => {
    const b = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4));
    return Uint8Array.from(b, (c) => c.charCodeAt(0)).buffer;
  };
  const bufToB64u = (buf) => {
    let s = '';
    for (const x of new Uint8Array(buf)) s += String.fromCharCode(x);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  };
  const ids = (list) => (list || []).map((c) => ({ ...c, id: b64uToBuf(c.id) }));

  function supported() {
    return typeof window !== 'undefined' && window.isSecureContext && !!window.PublicKeyCredential &&
      !!(navigator.credentials && navigator.credentials.get);
  }

  function toJSON(cred) {
    if (typeof cred.toJSON === 'function') return cred.toJSON();
    const r = cred.response, out = { id: cred.id, rawId: bufToB64u(cred.rawId), type: cred.type,
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {}, response: {
        clientDataJSON: bufToB64u(r.clientDataJSON) } };
    if (r.attestationObject) {
      out.response.attestationObject = bufToB64u(r.attestationObject);
      if (r.getTransports) out.response.transports = r.getTransports();
    } else {
      out.response.authenticatorData = bufToB64u(r.authenticatorData);
      out.response.signature = bufToB64u(r.signature);
      if (r.userHandle) out.response.userHandle = bufToB64u(r.userHandle);
    }
    return out;
  }

  async function get(options) {
    const pk = PublicKeyCredential.parseRequestOptionsFromJSON
      ? PublicKeyCredential.parseRequestOptionsFromJSON(options)
      : { ...options, challenge: b64uToBuf(options.challenge), allowCredentials: ids(options.allowCredentials) };
    return toJSON(await navigator.credentials.get({ publicKey: pk }));
  }

  async function create(options) {
    const pk = PublicKeyCredential.parseCreationOptionsFromJSON
      ? PublicKeyCredential.parseCreationOptionsFromJSON(options)
      : { ...options, challenge: b64uToBuf(options.challenge), user: { ...options.user, id: b64uToBuf(options.user.id) },
          excludeCredentials: ids(options.excludeCredentials) };
    return toJSON(await navigator.credentials.create({ publicKey: pk }));
  }

  // Verständliche Meldung für abgebrochene/abgelehnte Dialoge statt DOMException-Text
  function message(e) {
    if (e && e.name === 'NotAllowedError') return 'Abgebrochen oder Zeit abgelaufen.';
    if (e && e.name === 'InvalidStateError') return 'Dieses Gerät hat für dieses Konto schon einen Passkey.';
    if (e && e.name === 'SecurityError') return 'Passkeys gehen nur über die HTTPS-Adresse der App.';
    return (e && e.message) || 'Passkey-Fehler.';
  }

  if (typeof window !== 'undefined') window.passkey = { supported, get, create, message };
  if (typeof module !== 'undefined') module.exports = { b64uToBuf, bufToB64u };
})();
