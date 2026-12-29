"""SP-58b (b4): Standard-Nachrichtenvorlagen (E-Mail/WhatsApp) auf Französisch, Italienisch und Englisch.

Deutsch steht in ``appsettings.DEFAULTS`` (Schlüssel ``mail_subject`` …). Hier nur die Übersetzungen der
**Standardtexte**; sie werden als Standardwerte der Einstellungen ``<schlüssel>_<sprache>`` eingetragen und lassen sich
dort überschreiben. Welche Vorlage eine Nachricht bekommt, entscheidet ``appsettings.message()``.

Anrede wie auf der Einladungsseite: FR „vous“, IT „Lei“, EN „you“. Platzhalter müssen dieselben sein wie im deutschen
Text (Test ``tests/test_messages_i18n.py``). ``{grund}`` (Ablehnungsgrund) schreibt die Verwaltung frei – er bleibt
in der Sprache, in der er eingegeben wurde.
"""
from __future__ import annotations

KEYS = ("mail_subject", "mail_body", "whatsapp_text", "reminder_subject", "reminder_body",
        "reject_subject", "reject_body", "reject_whatsapp")
LANGS = ("fr", "it", "en")
# Vorlagen, die {link} enthalten müssen (Prüfung beim Speichern, wie beim deutschen Text)
NEED_LINK = ("mail_body", "whatsapp_text", "reminder_body", "reject_body", "reject_whatsapp")

TEXTS: dict[str, dict[str, str]] = {
    "fr": {
        "mail_subject": "Votre photo de portrait",
        "mail_body": ("Bonjour {name}\n\nVeuillez prendre votre photo de portrait via ce lien – directement avec votre "
                      "téléphone, sans inscription\u00a0:\n{link}\n\nLe lien est valable jusqu’au {gueltig_bis} et ne "
                      "peut être utilisé qu’une seule fois.\n\nMerci beaucoup\u00a0!"),
        "whatsapp_text": "Bonjour {name}, vous pouvez prendre ici votre photo de portrait (valable jusqu’au "
                         "{gueltig_bis})\u00a0: {link}",
        "reminder_subject": "Rappel\u00a0: votre photo de portrait",
        "reminder_body": ("Bonjour {name}\n\nNous n’avons pas encore de photo de portrait de vous. Cela ne prend que "
                          "deux minutes – directement avec votre téléphone, sans inscription\u00a0:\n{link}\n\nLe lien "
                          "est valable jusqu’au {gueltig_bis}. Les liens des messages précédents ne sont plus "
                          "valables.\n\nMerci beaucoup\u00a0!"),
        "reject_subject": "Veuillez reprendre votre photo de portrait",
        "reject_body": ("Bonjour {name}\n\nVotre photo n’a malheureusement pas pu être acceptée\u00a0: {grund}\n\n"
                        "Veuillez prendre une nouvelle photo via ce lien\u00a0:\n{link}\n\nLe lien est valable "
                        "jusqu’au {gueltig_bis}.\n\nMerci beaucoup\u00a0!"),
        "reject_whatsapp": ("Bonjour {name}, votre photo de portrait n’a malheureusement pas pu être acceptée "
                            "({grund}). Veuillez en prendre une nouvelle ici\u00a0: {link}"),
    },
    "it": {
        "mail_subject": "La Sua foto ritratto",
        "mail_body": ("Buongiorno {name}\n\nLa preghiamo di scattare la Sua foto ritratto tramite questo link – "
                      "direttamente con il telefono, senza registrazione:\n{link}\n\nIl link è valido fino al "
                      "{gueltig_bis} e può essere utilizzato una sola volta.\n\nGrazie mille!"),
        "whatsapp_text": "Buongiorno {name}, qui può scattare la Sua foto ritratto (valido fino al {gueltig_bis}): {link}",
        "reminder_subject": "Promemoria: la Sua foto ritratto",
        "reminder_body": ("Buongiorno {name}\n\nNon abbiamo ancora una Sua foto ritratto. Bastano due minuti – "
                          "direttamente con il telefono, senza registrazione:\n{link}\n\nIl link è valido fino al "
                          "{gueltig_bis}. I link dei messaggi precedenti non sono più validi.\n\nGrazie mille!"),
        "reject_subject": "La preghiamo di scattare di nuovo la Sua foto ritratto",
        "reject_body": ("Buongiorno {name}\n\nPurtroppo non è stato possibile accettare la Sua foto: {grund}\n\n"
                        "La preghiamo di scattare una nuova foto tramite questo link:\n{link}\n\nIl link è valido "
                        "fino al {gueltig_bis}.\n\nGrazie mille!"),
        "reject_whatsapp": ("Buongiorno {name}, purtroppo non è stato possibile accettare la Sua foto ritratto "
                            "({grund}). La preghiamo di scattarne una nuova qui: {link}"),
    },
    "en": {
        "mail_subject": "Your portrait photo",
        "mail_body": ("Hello {name}\n\nPlease take your portrait photo using this link – directly with your phone, "
                      "no sign-up needed:\n{link}\n\nThe link is valid until {gueltig_bis} and can be used once."
                      "\n\nThank you very much!"),
        "whatsapp_text": "Hello {name}, you can take your portrait photo here (valid until {gueltig_bis}): {link}",
        "reminder_subject": "Reminder: your portrait photo",
        "reminder_body": ("Hello {name}\n\nWe do not have a portrait photo of you yet. It only takes two minutes – "
                          "directly with your phone, no sign-up needed:\n{link}\n\nThe link is valid until "
                          "{gueltig_bis}. Links from earlier messages are no longer valid.\n\nThank you very much!"),
        "reject_subject": "Please take your portrait photo again",
        "reject_body": ("Hello {name}\n\nUnfortunately, your photo could not be accepted: {grund}\n\nPlease take a "
                        "new photo using this link:\n{link}\n\nThe link is valid until {gueltig_bis}.\n\n"
                        "Thank you very much!"),
        "reject_whatsapp": ("Hello {name}, unfortunately your portrait photo could not be accepted ({grund}). "
                            "Please take a new one here: {link}"),
    },
}
