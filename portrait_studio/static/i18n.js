// SP-58b: Mehrsprachigkeit der öffentlichen Aufnahmeseiten (Deutsch, Français, Italiano, English).
//
// Grundsatz: Deutsch ist die Quellsprache und steht direkt im HTML bzw. als Rückfall im JavaScript. Dieses Modul
// enthält nur die Übersetzungen (en/fr/it). Fehlt ein Schlüssel, bleibt der deutsche Text – nie ein leeres Feld.
//
//   psT(key, de, vars)   -> Text in der aktuellen Sprache; {name}-Platzhalter werden ersetzt (nur Text, nie HTML)
//   psApply(root)        -> übersetzt alle Elemente mit data-i18n (Text), data-i18n-alt, data-i18n-ph (placeholder),
//                           data-i18n-label (aria-label); merkt sich den deutschen Ausgangstext im Element
//   psLangSwitch(el, cb) -> Sprachwahl: Schaltflächen mit Eigennamen („Deutsch“, „Français“ …, keine Flaggen),
//                           lang-Attribut je Schaltfläche, aria-pressed für die aktive Sprache (WCAG 3.1.1/3.1.2)
//   psLang()             -> aktuelle Sprache. Reihenfolge: gemerkte Wahl (localStorage) > Browsersprache > Deutsch
//
// Beim Wechsel setzt psSetLang() <html lang> neu (Screenreader-Aussprache) und bleibt auf derselben Seite (kein
// Neuladen – der Einladungs-Token im #-Fragment und der Aufnahme-Zustand bleiben erhalten).
// Ohne window (node-Tests) liefert psT immer den deutschen Text.
(function () {
  const LANGS = { de: 'Deutsch', fr: 'Français', it: 'Italiano', en: 'English' };

  // Befund-Texte (Server-Prüfung, Codes aus pipeline/quality.py) – Server liefert Deutsch, hier die Übersetzungen
  const Q = {
    en: {
      'q.multiple_faces.text': 'Several faces detected – the largest one was used.',
      'q.multiple_faces.tip': 'Be alone in the picture; avoid other people or photos in the background.',
      'q.low_resolution.text': 'The face is very small or low-resolution in the photo – please move closer to the camera.',
      'q.low_resolution.tip': 'Move closer (head to chest fills the picture) and use the main camera instead of zoom.',
      'q.head_tilted.text': 'The head is strongly tilted – please hold it straight.',
      'q.head_tilted.tip': 'Keep your head straight, phone upright and at eye level.',
      'q.head_turned.text': 'The head is turned to the side – please look straight into the camera.',
      'q.head_turned.tip': 'Turn shoulders and face towards the camera and look directly into the lens.',
      'q.head_pitched.text': 'The head is tilted up or down – please look straight into the camera.',
      'q.head_pitched.tip': 'Keep your chin level (neither raised nor lowered), phone at eye level rather than above or below.',
      'q.eyes_closed.text': 'The eyes appear closed – please look into the camera with your eyes open.',
      'q.eyes_closed.tip': 'Keep your eyes open and look into the lens when the photo is taken; if the light dazzles you, turn slightly.',
      'q.blurry.text': 'The picture looks blurred – hold the camera steady / clean the lens.',
      'q.blurry.tip': 'Hold the phone steady, tap the face briefly to focus, wipe the lens.',
      'q.too_dark.text': 'The face is very dark – please turn towards the light.',
      'q.too_dark.tip': 'More light: turn your face towards the window or switch on the room light.',
      'q.too_bright.text': 'The face is overexposed – avoid direct sun and flash.',
      'q.too_bright.tip': 'Avoid direct sun and flash – shade or window light is better.',
      'q.backlit.text': 'Backlight: the face is in shadow and the background is very bright.',
      'q.backlit.tip': 'Do not stand with your back to the window or sun – the light should come from the front.',
      'q.head_cropped.text': 'The head touches the top edge – a little more distance / hold the camera higher.',
      'q.head_cropped.tip': 'Step back a little or hold the phone slightly higher so there is space above the head.',
      'q.shoulders_cropped.text': 'The shoulders are missing – hold the camera a little further away.',
      'q.shoulders_cropped.tip': 'Step back a little so that shoulders and chest are fully in the picture.',
      'q.no_face.text': 'No face was detected.',
      'q.no_face.tip': 'Face straight towards the camera, not covered (hair, hand, mask).',
    },
    fr: {
      'q.multiple_faces.text': 'Plusieurs visages détectés – le plus grand a été utilisé.',
      'q.multiple_faces.tip': 'Soyez seul·e sur l’image ; évitez d’autres personnes ou photos à l’arrière-plan.',
      'q.low_resolution.text': 'Le visage est très petit ou de faible résolution – veuillez vous rapprocher de l’appareil.',
      'q.low_resolution.tip': 'Rapprochez-vous (de la tête à la poitrine dans l’image) et utilisez la caméra principale plutôt que le zoom.',
      'q.head_tilted.text': 'La tête est fortement inclinée – veuillez la tenir droite.',
      'q.head_tilted.tip': 'Tenez la tête droite, le téléphone vertical et à hauteur des yeux.',
      'q.head_turned.text': 'La tête est tournée sur le côté – veuillez regarder droit dans l’objectif.',
      'q.head_turned.tip': 'Tournez les épaules et le visage vers l’appareil et regardez directement l’objectif.',
      'q.head_pitched.text': 'La tête est inclinée vers le haut ou le bas – veuillez regarder droit dans l’objectif.',
      'q.head_pitched.tip': 'Gardez le menton droit (ni levé ni baissé), téléphone à hauteur des yeux plutôt qu’au-dessus ou en dessous.',
      'q.eyes_closed.text': 'Les yeux semblent fermés – veuillez regarder l’objectif les yeux ouverts.',
      'q.eyes_closed.tip': 'Gardez les yeux ouverts et regardez l’objectif au déclenchement ; si la lumière éblouit, tournez-vous un peu.',
      'q.blurry.text': 'L’image semble floue – tenez l’appareil immobile / nettoyez l’objectif.',
      'q.blurry.tip': 'Tenez le téléphone immobile, touchez brièvement le visage (mise au point), essuyez l’objectif.',
      'q.too_dark.text': 'Le visage est très sombre – veuillez vous tourner vers la lumière.',
      'q.too_dark.tip': 'Plus de lumière : tournez le visage vers la fenêtre ou allumez la lumière.',
      'q.too_bright.text': 'Le visage est surexposé – évitez le soleil direct et le flash.',
      'q.too_bright.tip': 'Évitez le soleil direct et le flash – l’ombre ou la lumière d’une fenêtre conviennent mieux.',
      'q.backlit.text': 'Contre-jour : le visage est dans l’ombre, l’arrière-plan est très clair.',
      'q.backlit.tip': 'Ne vous placez pas dos à la fenêtre ou au soleil – la lumière doit venir de face.',
      'q.head_cropped.text': 'La tête touche le bord supérieur – un peu plus de distance / appareil plus haut.',
      'q.head_cropped.tip': 'Reculez un peu ou tenez le téléphone un peu plus haut pour laisser de la place au-dessus de la tête.',
      'q.shoulders_cropped.text': 'Les épaules manquent sur l’image – tenez l’appareil un peu plus loin.',
      'q.shoulders_cropped.tip': 'Reculez un peu pour que les épaules et la poitrine soient entièrement dans l’image.',
      'q.no_face.text': 'Aucun visage n’a été détecté.',
      'q.no_face.tip': 'Visage face à l’appareil, non couvert (cheveux, main, masque).',
    },
    it: {
      'q.multiple_faces.text': 'Rilevati più volti – è stato usato quello più grande.',
      'q.multiple_faces.tip': 'Stia da solo/a nell’immagine; eviti altre persone o foto sullo sfondo.',
      'q.low_resolution.text': 'Il volto è molto piccolo o a bassa risoluzione – si avvicini alla fotocamera.',
      'q.low_resolution.tip': 'Si avvicini (dalla testa al petto nell’immagine) e usi la fotocamera principale invece dello zoom.',
      'q.head_tilted.text': 'La testa è molto inclinata – la tenga dritta.',
      'q.head_tilted.tip': 'Tenga la testa dritta, il telefono verticale e all’altezza degli occhi.',
      'q.head_turned.text': 'La testa è girata di lato – guardi dritto nella fotocamera.',
      'q.head_turned.tip': 'Giri spalle e viso verso la fotocamera e guardi direttamente nell’obiettivo.',
      'q.head_pitched.text': 'La testa è inclinata in alto o in basso – guardi dritto nella fotocamera.',
      'q.head_pitched.tip': 'Tenga il mento dritto (né alzato né abbassato), telefono all’altezza degli occhi.',
      'q.eyes_closed.text': 'Gli occhi sembrano chiusi – guardi nella fotocamera con gli occhi aperti.',
      'q.eyes_closed.tip': 'Tenga gli occhi aperti e guardi nell’obiettivo allo scatto; se la luce abbaglia, si giri leggermente.',
      'q.blurry.text': 'L’immagine sembra sfocata – tenga ferma la fotocamera / pulisca l’obiettivo.',
      'q.blurry.tip': 'Tenga fermo il telefono, tocchi brevemente il viso (messa a fuoco), pulisca l’obiettivo.',
      'q.too_dark.text': 'Il volto è molto scuro – si giri verso la luce.',
      'q.too_dark.tip': 'Più luce: giri il viso verso la finestra o accenda la luce.',
      'q.too_bright.text': 'Il volto è sovraesposto – eviti il sole diretto e il flash.',
      'q.too_bright.tip': 'Eviti il sole diretto e il flash – l’ombra o la luce di una finestra sono migliori.',
      'q.backlit.text': 'Controluce: il volto è in ombra, lo sfondo è molto chiaro.',
      'q.backlit.tip': 'Non stia con la schiena verso la finestra o il sole – la luce deve arrivare da davanti.',
      'q.head_cropped.text': 'La testa tocca il bordo superiore – un po’ più di distanza / fotocamera più in alto.',
      'q.head_cropped.tip': 'Si allontani un po’ o tenga il telefono un po’ più in alto, così resta spazio sopra la testa.',
      'q.shoulders_cropped.text': 'Mancano le spalle – tenga la fotocamera un po’ più lontano.',
      'q.shoulders_cropped.tip': 'Si allontani un po’ in modo che spalle e petto siano interamente nell’immagine.',
      'q.no_face.text': 'Non è stato rilevato alcun volto.',
      'q.no_face.tip': 'Viso rivolto alla fotocamera, non coperto (capelli, mano, mascherina).',
    },
  };

  // Seitentexte (Einladungsseite, Vorprüfung, Fortschritt, Live-Kamera)
  const UI = {
    en: {
      'lang.label': 'Language',
      'page.title': 'Portrait photo',
      'inv.title_for': 'Portrait photo for {name}',
      'inv.org': 'Invitation from {org}',
      'inv.checking': 'Checking link …',
      'inv.intro': 'Take a photo. You will then see the finished portrait and decide whether to keep it or take a new one.',
      'inv.ai': ' The photo is automatically retouched by an AI service (OpenAI, USA) – without your name.',
      'inv.howto_alt': 'Instructions: 1. Good light, face towards the window. 2. Calm, plain background. 3. Have a second person take the photo at eye level. 4. Head, shoulders and chest fully in the picture.',
      'inv.tip1': 'Good light: face towards the window, no backlight',
      'inv.tip2': 'Calm, light and plain background',
      'inv.tip3': 'Have a second person take the photo (no selfie), phone at eye level',
      'inv.tip4': 'Head, shoulders and chest fully in the picture, look straight into the camera',
      'inv.styling': 'Clothing & appearance',
      'inv.live': '🎥 Live camera with guidance',
      'inv.cam': '📷 Take photo',
      'inv.pick': 'Choose from gallery',
      'inv.decline_q': 'You would rather not provide a photo?',
      'inv.decline_btn': 'I do not want a photo',
      'inv.decline_info': 'Instead of a photo, a neutral placeholder (avatar) can be shown. Would you like to choose one?',
      'inv.avatars': 'Choose avatar',
      'av.f': 'female', 'av.m': 'male', 'av.n': 'neutral', 'av.none': 'no avatar',
      'inv.decline_note': 'The link will then become invalid and you will not receive any more reminders. If you change your mind, please contact the administration.',
      'inv.decline_ok': 'Do not provide a photo',
      'inv.back': 'Back',
      'inv.pre_title': 'Please check briefly',
      'inv.retake': '📷 Take again',
      'inv.use_anyway': 'Use anyway',
      'inv.busy': '⏳ Your photo is being processed …',
      'inv.dur': 'This usually takes 5–20 seconds.',
      'inv.dur_ai': 'This usually takes 20–60 seconds.',
      'inv.preview_alt': 'Preview of the portrait',
      'inv.agree_q': 'Do you agree with this picture?',
      'inv.by_self': 'I consent myself',
      'inv.by_rep': 'I consent as an authorised representative',
      'inv.rep_ph': 'Name of the authorised representative',
      'inv.yes': '✅ Yes, I agree with the picture',
      'inv.no': '🔄 No, I want to take a new photo',
      'inv.no_pick': '… or choose another photo from the gallery',
      'inv.yes_note': 'The photo is only accepted with “Yes” – after that this link is no longer valid.',
      'inv.rejected': 'The photo does not meet the requirements yet. Please change the point above and then take a new photo.',
      'inv.retry': '📷 Take a new photo',
      'inv.link_invalid': 'This link is not valid.',
      'inv.link_incomplete': 'The link is incomplete – please open the whole link.',
      'inv.error': 'Error: {msg}',
      'inv.first': 'Most important first:',
      'inv.reason': 'Reason: {text}',
      'inv.more': 'More hints ({n})',
      'inv.saving': '⏳ Saving …',
      'inv.done_pending': '✅ Thank you! Your photo has been submitted and will be checked briefly. If a new photo is needed, you will receive a new link. This link is no longer valid.',
      'inv.done': '✅ Thank you! Your photo has been accepted. This link is no longer valid.',
      'inv.declined': 'All right – no photo of you will be used. You will not receive any more reminders. This link is no longer valid.',
      'inv.declined_av': 'All right – no photo of you will be used, but the chosen avatar instead. You will not receive any more reminders. This link is no longer valid.',
      'src.link': 'Source code (AGPL-3.0)',
      'err.rate': 'Too many requests – please try again later.',
      'err.link_unknown': 'Unknown link – please open the complete link.',
      'err.used': 'This link has already been used – the photo has been submitted.',
      'err.revoked': 'This link is no longer valid – please use the link from the most recent message.',
      'err.expired': 'This link has expired.',
      'err.link_gone': 'This link is no longer valid.',
      'err.too_many_photos': 'Too many photos in a short time – please try again later.',
      'err.no_photo': 'Please take a photo first.',
      'err.not_passed': 'The photo did not pass the check – please take a new one.',
      'err.consent_missing': 'Without consent the photo cannot be submitted.',
      'err.rep_missing': 'Please enter the name of the authorised representative.',
      'err.too_large': 'The file is too large – please send a normal photo from the camera.',
      'err.no_face': 'No face detected. Please take the photo from the front, well lit and not too far away.',
      'err.bad_image': 'The photo could not be read – please send it as JPEG or PNG.',
      'err.unavailable': 'This function is currently not available. Please contact the administration.',
      'err.self_missing': 'Please enter your staff number and last name, or your e-mail address.',
      'neu.title': 'Request a new portrait photo',
      'neu.intro': 'Do you need a new photo for your ID badge, team page or documentation? Enter your details – you will receive a personal link to take the photo directly with your phone.',
      'neu.nr': 'Staff number',
      'neu.ln': 'Last name',
      'neu.or': '– or –',
      'neu.em': 'E-mail address (as in the staff directory)',
      'neu.go': 'Request link',
      'neu.answer': 'Thank you! If your details match our directory, you will shortly receive a link by e-mail or the administration will contact you.',
      'pc.low_res.text': 'The photo is very small ({w}×{h} pixels).',
      'pc.low_res.tip': 'Please take a new photo with the camera instead of using a crop or a thumbnail.',
      'pc.blurry.text': 'The photo looks blurred.',
      'pc.too_dark.text': 'The photo is very dark overall.',
      'pc.too_bright.text': 'Large parts of the photo are overexposed.',
      'pc.multi.text': '{n} faces detected.',
      'busy.1': 'Uploading photo …',
      'busy.2': 'Finding and aligning the face …',
      'busy.3': 'Removing the background …',
      'busy.4': 'Adjusting exposure and white balance …',
      'busy.ai': 'AI retouching in progress – this takes a little longer …',
      'busy.slow': 'Taking longer than usual – please keep the page open …',
      'lc.noface': 'No face in the picture – bring the person into the frame.',
      'lc.closer': 'Move closer.',
      'lc.further': 'Move a little further away – the shoulders should be in the picture.',
      'lc.left': 'Pan the camera slightly to the left.',
      'lc.right': 'Pan the camera slightly to the right.',
      'lc.lower': 'Hold the camera a little lower (eye level).',
      'lc.higher': 'Hold the camera a little higher (eye level).',
      'lc.video': 'Camera image with frame for head and shoulders',
      'lc.starting': 'Starting camera …',
      'lc.shoot': '📸 Take picture',
      'lc.flip': '🔄 Switch camera',
      'lc.lens': '🔭 Switch lens',
      'lc.cancel': 'Cancel',
      'lc.unavailable': 'Camera not available ({err}). Please press “Cancel” and take the photo normally.',
      'lc.one': 'Only one person in the picture.',
      'lc.ok': '✔ Face detected – looks good, take the picture now.',
      'lc.ok_nodetect': 'Head in the oval, shoulders in the picture – then take the picture.',
    },
    fr: {
      'lang.label': 'Langue',
      'page.title': 'Photo portrait',
      'inv.title_for': 'Photo portrait pour {name}',
      'inv.org': 'Invitation de {org}',
      'inv.checking': 'Vérification du lien …',
      'inv.intro': 'Prenez une photo. Vous verrez ensuite le portrait terminé et déciderez de le garder ou d’en prendre une nouvelle.',
      'inv.ai': ' La photo est retouchée automatiquement par un service d’IA (OpenAI, États-Unis) – sans votre nom.',
      'inv.howto_alt': 'Instructions : 1. Bonne lumière, visage tourné vers la fenêtre. 2. Arrière-plan calme et uni. 3. Faites-vous photographier par une deuxième personne à hauteur des yeux. 4. Tête, épaules et poitrine entièrement dans l’image.',
      'inv.tip1': 'Bonne lumière : visage tourné vers la fenêtre, pas de contre-jour',
      'inv.tip2': 'Arrière-plan calme, clair et uni',
      'inv.tip3': 'Faites-vous photographier par une deuxième personne (pas de selfie), téléphone à hauteur des yeux',
      'inv.tip4': 'Tête, épaules et poitrine entièrement dans l’image, regard droit vers l’appareil',
      'inv.styling': 'Tenue et apparence',
      'inv.live': '🎥 Caméra en direct avec aide',
      'inv.cam': '📷 Prendre une photo',
      'inv.pick': 'Choisir dans la galerie',
      'inv.decline_q': 'Vous ne souhaitez pas fournir de photo ?',
      'inv.decline_btn': 'Je ne veux pas de photo',
      'inv.decline_info': 'À la place d’une photo, un espace réservé neutre (avatar) peut être affiché. Souhaitez-vous en choisir un ?',
      'inv.avatars': 'Choisir un avatar',
      'av.f': 'féminin', 'av.m': 'masculin', 'av.n': 'neutre', 'av.none': 'pas d’avatar',
      'inv.decline_note': 'Le lien ne sera ensuite plus valable et vous ne recevrez plus de rappels. Si vous changez d’avis, adressez-vous à l’administration.',
      'inv.decline_ok': 'Ne pas fournir de photo',
      'inv.back': 'Retour',
      'inv.pre_title': 'Veuillez vérifier rapidement',
      'inv.retake': '📷 Reprendre',
      'inv.use_anyway': 'Utiliser quand même',
      'inv.busy': '⏳ Votre photo est en cours de traitement …',
      'inv.dur': 'Cela prend généralement 5 à 20 secondes.',
      'inv.dur_ai': 'Cela prend généralement 20 à 60 secondes.',
      'inv.preview_alt': 'Aperçu du portrait',
      'inv.agree_q': 'Êtes-vous d’accord avec cette image ?',
      'inv.by_self': 'Je donne mon consentement moi-même',
      'inv.by_rep': 'Je donne mon consentement en tant que représentant·e légal·e',
      'inv.rep_ph': 'Nom du ou de la représentant·e légal·e',
      'inv.yes': '✅ Oui, je suis d’accord avec l’image',
      'inv.no': '🔄 Non, je veux prendre une nouvelle photo',
      'inv.no_pick': '… ou choisir une autre photo dans la galerie',
      'inv.yes_note': 'La photo n’est reprise qu’avec « Oui » – ensuite ce lien n’est plus valable.',
      'inv.rejected': 'La photo ne remplit pas encore les exigences. Veuillez corriger le point ci-dessus, puis prendre une nouvelle photo.',
      'inv.retry': '📷 Prendre une nouvelle photo',
      'inv.link_invalid': 'Ce lien n’est pas valable.',
      'inv.link_incomplete': 'Le lien est incomplet – veuillez ouvrir le lien entier.',
      'inv.error': 'Erreur : {msg}',
      'inv.first': 'Le plus important d’abord :',
      'inv.reason': 'Raison : {text}',
      'inv.more': 'Autres remarques ({n})',
      'inv.saving': '⏳ Enregistrement …',
      'inv.done_pending': '✅ Merci ! Votre photo a été transmise et sera brièvement vérifiée. Si une nouvelle photo est nécessaire, vous recevrez un nouveau lien. Ce lien n’est plus valable.',
      'inv.done': '✅ Merci ! Votre photo a été reprise. Ce lien n’est plus valable.',
      'inv.declined': 'D’accord – aucune photo de vous ne sera utilisée. Vous ne recevrez plus de rappels. Ce lien n’est plus valable.',
      'inv.declined_av': 'D’accord – aucune photo de vous ne sera utilisée, mais l’avatar choisi. Vous ne recevrez plus de rappels. Ce lien n’est plus valable.',
      'src.link': 'Code source (AGPL-3.0)',
      'err.rate': 'Trop de demandes – veuillez réessayer plus tard.',
      'err.link_unknown': 'Lien inconnu – veuillez ouvrir le lien complet.',
      'err.used': 'Ce lien a déjà été utilisé – la photo a été transmise.',
      'err.revoked': 'Ce lien n’est plus valable – veuillez utiliser le lien du message le plus récent.',
      'err.expired': 'Ce lien a expiré.',
      'err.link_gone': 'Ce lien n’est plus valable.',
      'err.too_many_photos': 'Trop de photos en peu de temps – veuillez réessayer plus tard.',
      'err.no_photo': 'Veuillez d’abord prendre une photo.',
      'err.not_passed': 'La photo n’a pas passé le contrôle – veuillez en prendre une nouvelle.',
      'err.consent_missing': 'Sans consentement, la photo ne peut pas être transmise.',
      'err.rep_missing': 'Veuillez indiquer le nom de la personne représentante légale.',
      'err.too_large': 'Le fichier est trop volumineux – veuillez envoyer une photo normale de l’appareil photo.',
      'err.no_face': 'Aucun visage détecté. Veuillez prendre la photo de face, bien éclairée et pas de trop loin.',
      'err.bad_image': 'La photo n’a pas pu être lue – veuillez l’envoyer au format JPEG ou PNG.',
      'err.unavailable': 'Cette fonction n’est pas disponible pour le moment. Veuillez vous adresser à l’administration.',
      'err.self_missing': 'Veuillez indiquer votre numéro de personnel et votre nom de famille, ou votre adresse e-mail.',
      'neu.title': 'Demander une nouvelle photo de portrait',
      'neu.intro': 'Vous avez besoin d’une nouvelle photo pour votre badge, la page de l’équipe ou la documentation ? Saisissez vos données – vous recevrez un lien personnel pour prendre la photo directement avec votre téléphone.',
      'neu.nr': 'Numéro de personnel',
      'neu.ln': 'Nom de famille',
      'neu.or': '– ou –',
      'neu.em': 'Adresse e-mail (comme dans l’annuaire du personnel)',
      'neu.go': 'Demander le lien',
      'neu.answer': 'Merci ! Si vos données correspondent à notre annuaire, vous recevrez sous peu un lien par e-mail ou l’administration vous contactera.',
      'pc.low_res.text': 'La photo est très petite ({w}×{h} pixels).',
      'pc.low_res.tip': 'Veuillez reprendre la photo avec l’appareil au lieu d’utiliser un recadrage ou une miniature.',
      'pc.blurry.text': 'La photo semble floue.',
      'pc.too_dark.text': 'La photo est globalement très sombre.',
      'pc.too_bright.text': 'De grandes parties de la photo sont surexposées.',
      'pc.multi.text': '{n} visages détectés.',
      'busy.1': 'Envoi de la photo …',
      'busy.2': 'Recherche et alignement du visage …',
      'busy.3': 'Détourage de l’arrière-plan …',
      'busy.4': 'Ajustement de l’exposition et de la balance des blancs …',
      'busy.ai': 'Retouche par IA en cours – cela prend un peu plus de temps …',
      'busy.slow': 'Plus long que d’habitude – veuillez laisser la page ouverte …',
      'lc.noface': 'Aucun visage dans l’image – amenez la personne dans le cadre.',
      'lc.closer': 'Rapprochez-vous.',
      'lc.further': 'Reculez un peu – les épaules doivent être dans l’image.',
      'lc.left': 'Tournez légèrement l’appareil vers la gauche.',
      'lc.right': 'Tournez légèrement l’appareil vers la droite.',
      'lc.lower': 'Tenez l’appareil un peu plus bas (hauteur des yeux).',
      'lc.higher': 'Tenez l’appareil un peu plus haut (hauteur des yeux).',
      'lc.video': 'Image de la caméra avec cadre pour la tête et les épaules',
      'lc.starting': 'Démarrage de la caméra …',
      'lc.shoot': '📸 Déclencher',
      'lc.flip': '🔄 Changer de caméra',
      'lc.lens': '🔭 Changer d’objectif',
      'lc.cancel': 'Annuler',
      'lc.unavailable': 'Caméra indisponible ({err}). Veuillez appuyer sur « Annuler » et prendre la photo normalement.',
      'lc.one': 'Une seule personne dans l’image.',
      'lc.ok': '✔ Visage détecté – c’est bon, déclenchez maintenant.',
      'lc.ok_nodetect': 'Tête dans l’ovale, épaules dans l’image – puis déclenchez.',
    },
    it: {
      'lang.label': 'Lingua',
      'page.title': 'Foto ritratto',
      'inv.title_for': 'Foto ritratto per {name}',
      'inv.org': 'Invito da {org}',
      'inv.checking': 'Verifica del link …',
      'inv.intro': 'Scatti una foto. Vedrà poi il ritratto finito e deciderà se tenerlo o scattarne uno nuovo.',
      'inv.ai': ' La foto viene ritoccata automaticamente da un servizio di IA (OpenAI, USA) – senza il Suo nome.',
      'inv.howto_alt': 'Istruzioni: 1. Buona luce, viso verso la finestra. 2. Sfondo tranquillo e uniforme. 3. Farsi fotografare da una seconda persona all’altezza degli occhi. 4. Testa, spalle e petto interamente nell’immagine.',
      'inv.tip1': 'Buona luce: viso verso la finestra, niente controluce',
      'inv.tip2': 'Sfondo tranquillo, chiaro e uniforme',
      'inv.tip3': 'Farsi fotografare da una seconda persona (niente selfie), telefono all’altezza degli occhi',
      'inv.tip4': 'Testa, spalle e petto interamente nell’immagine, sguardo dritto nella fotocamera',
      'inv.styling': 'Abbigliamento e aspetto',
      'inv.live': '🎥 Fotocamera dal vivo con aiuto',
      'inv.cam': '📷 Scatta foto',
      'inv.pick': 'Scegli dalla galleria',
      'inv.decline_q': 'Preferisce non fornire una foto?',
      'inv.decline_btn': 'Non voglio una foto',
      'inv.decline_info': 'Invece di una foto può essere mostrato un segnaposto neutro (avatar). Desidera sceglierne uno?',
      'inv.avatars': 'Scegli avatar',
      'av.f': 'femminile', 'av.m': 'maschile', 'av.n': 'neutro', 'av.none': 'nessun avatar',
      'inv.decline_note': 'Il link non sarà poi più valido e non riceverà più promemoria. Se cambia idea, si rivolga all’amministrazione.',
      'inv.decline_ok': 'Non fornire una foto',
      'inv.back': 'Indietro',
      'inv.pre_title': 'Per favore controlli brevemente',
      'inv.retake': '📷 Scatta di nuovo',
      'inv.use_anyway': 'Usa comunque',
      'inv.busy': '⏳ La Sua foto è in elaborazione …',
      'inv.dur': 'Di solito ci vogliono 5–20 secondi.',
      'inv.dur_ai': 'Di solito ci vogliono 20–60 secondi.',
      'inv.preview_alt': 'Anteprima del ritratto',
      'inv.agree_q': 'È d’accordo con questa immagine?',
      'inv.by_self': 'Do il consenso personalmente',
      'inv.by_rep': 'Do il consenso come rappresentante legale',
      'inv.rep_ph': 'Nome del/della rappresentante legale',
      'inv.yes': '✅ Sì, sono d’accordo con l’immagine',
      'inv.no': '🔄 No, voglio scattare una nuova foto',
      'inv.no_pick': '… oppure scegliere un’altra foto dalla galleria',
      'inv.yes_note': 'La foto viene ripresa solo con «Sì» – dopo questo link non è più valido.',
      'inv.rejected': 'La foto non soddisfa ancora i requisiti. Corregga il punto sopra e poi scatti una nuova foto.',
      'inv.retry': '📷 Scatta una nuova foto',
      'inv.link_invalid': 'Questo link non è valido.',
      'inv.link_incomplete': 'Il link è incompleto – apra il link intero.',
      'inv.error': 'Errore: {msg}',
      'inv.first': 'La cosa più importante:',
      'inv.reason': 'Motivo: {text}',
      'inv.more': 'Altre indicazioni ({n})',
      'inv.saving': '⏳ Salvataggio …',
      'inv.done_pending': '✅ Grazie! La Sua foto è stata trasmessa e verrà controllata brevemente. Se serve una nuova foto, riceverà un nuovo link. Questo link non è più valido.',
      'inv.done': '✅ Grazie! La Sua foto è stata ripresa. Questo link non è più valido.',
      'inv.declined': 'D’accordo – non verrà usata nessuna Sua foto. Non riceverà più promemoria. Questo link non è più valido.',
      'inv.declined_av': 'D’accordo – non verrà usata nessuna Sua foto, ma l’avatar scelto. Non riceverà più promemoria. Questo link non è più valido.',
      'src.link': 'Codice sorgente (AGPL-3.0)',
      'err.rate': 'Troppe richieste – riprovi più tardi.',
      'err.link_unknown': 'Link sconosciuto – apra il link completo.',
      'err.used': 'Questo link è già stato utilizzato – la foto è stata consegnata.',
      'err.revoked': 'Questo link non è più valido – utilizzi il link del messaggio più recente.',
      'err.expired': 'Questo link è scaduto.',
      'err.link_gone': 'Questo link non è più valido.',
      'err.too_many_photos': 'Troppe foto in poco tempo – riprovi più tardi.',
      'err.no_photo': 'Per favore scatti prima una foto.',
      'err.not_passed': 'La foto non ha superato il controllo – ne scatti una nuova.',
      'err.consent_missing': 'Senza consenso la foto non può essere consegnata.',
      'err.rep_missing': 'Indichi il nome del rappresentante legale.',
      'err.too_large': 'Il file è troppo grande – invii una normale foto della fotocamera.',
      'err.no_face': 'Nessun volto riconosciuto. Scatti la foto frontalmente, con buona luce e non troppo da lontano.',
      'err.bad_image': 'Non è stato possibile leggere la foto – la invii in formato JPEG o PNG.',
      'err.unavailable': 'Questa funzione al momento non è disponibile. Si rivolga all’amministrazione.',
      'err.self_missing': 'Indichi il numero del personale e il cognome, oppure l’indirizzo e-mail.',
      'neu.title': 'Richiedere una nuova foto ritratto',
      'neu.intro': 'Le serve una nuova foto per il badge, la pagina del team o la documentazione? Inserisca i Suoi dati – riceverà un link personale per scattare la foto direttamente con il telefono.',
      'neu.nr': 'Numero del personale',
      'neu.ln': 'Cognome',
      'neu.or': '– oppure –',
      'neu.em': 'Indirizzo e-mail (come nell’elenco del personale)',
      'neu.go': 'Richiedere il link',
      'neu.answer': 'Grazie! Se i Suoi dati corrispondono al nostro elenco, riceverà a breve un link per e-mail oppure l’amministrazione La contatterà.',
      'pc.low_res.text': 'La foto è molto piccola ({w}×{h} pixel).',
      'pc.low_res.tip': 'Scatti una nuova foto con la fotocamera invece di usare un ritaglio o un’anteprima.',
      'pc.blurry.text': 'La foto sembra sfocata.',
      'pc.too_dark.text': 'La foto è nel complesso molto scura.',
      'pc.too_bright.text': 'Ampie parti della foto sono sovraesposte.',
      'pc.multi.text': '{n} volti rilevati.',
      'busy.1': 'Caricamento della foto …',
      'busy.2': 'Ricerca e allineamento del volto …',
      'busy.3': 'Scontorno dello sfondo …',
      'busy.4': 'Regolazione di esposizione e bilanciamento del bianco …',
      'busy.ai': 'Ritocco con IA in corso – richiede un po’ più di tempo …',
      'busy.slow': 'Più lungo del solito – lasci la pagina aperta …',
      'lc.noface': 'Nessun volto nell’immagine – porti la persona nella cornice.',
      'lc.closer': 'Si avvicini.',
      'lc.further': 'Si allontani un po’ – le spalle devono essere nell’immagine.',
      'lc.left': 'Ruoti leggermente la fotocamera verso sinistra.',
      'lc.right': 'Ruoti leggermente la fotocamera verso destra.',
      'lc.lower': 'Tenga la fotocamera un po’ più in basso (altezza degli occhi).',
      'lc.higher': 'Tenga la fotocamera un po’ più in alto (altezza degli occhi).',
      'lc.video': 'Immagine della fotocamera con cornice per testa e spalle',
      'lc.starting': 'Avvio della fotocamera …',
      'lc.shoot': '📸 Scatta',
      'lc.flip': '🔄 Cambia fotocamera',
      'lc.lens': '🔭 Cambia obiettivo',
      'lc.cancel': 'Annulla',
      'lc.unavailable': 'Fotocamera non disponibile ({err}). Prema «Annulla» e scatti la foto normalmente.',
      'lc.one': 'Solo una persona nell’immagine.',
      'lc.ok': '✔ Volto rilevato – va bene, scatti ora.',
      'lc.ok_nodetect': 'Testa nell’ovale, spalle nell’immagine – poi scatti.',
    },
  };
  const DICT = {};
  for (const l of ['en', 'fr', 'it']) DICT[l] = Object.assign({}, Q[l], UI[l]);

  const KEY = 'ps_lang';
  const hasWin = typeof window !== 'undefined';
  let current = 'de';

  // Platzhalter {name} ersetzen; Werte bleiben Text (Aufrufer setzt mit textContent ein)
  function fill(s, vars) {
    return vars ? String(s).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : String(s);
  }

  function detect(stored, browser) {
    if (stored && LANGS[stored]) return stored;
    for (const b of browser || []) { const p = String(b).slice(0, 2).toLowerCase(); if (LANGS[p]) return p; }
    return 'de';
  }

  function t(key, de, vars) {
    const d = current !== 'de' && DICT[current];
    return fill(d && key in d ? d[key] : de, vars);
  }

  // Alle markierten Elemente übersetzen. Deutscher Ausgangstext wird beim ersten Mal gemerkt (data-de-*).
  function apply(root) {
    const r = root || document;
    const map = [['i18n', null], ['i18nAlt', 'alt'], ['i18nPh', 'placeholder'], ['i18nLabel', 'aria-label']];
    for (const [ds, attr] of map) {
      const sel = '[data-' + ds.replace(/[A-Z]/g, c => '-' + c.toLowerCase()) + ']';
      r.querySelectorAll(sel).forEach(el => {
        const store = 'de' + ds;
        if (!(store in el.dataset)) el.dataset[store] = attr ? (el.getAttribute(attr) || '') : el.textContent;
        const txt = t(el.dataset[ds], el.dataset[store]);
        if (attr) el.setAttribute(attr, txt); else el.textContent = txt;
      });
    }
  }

  const listeners = [];
  function setLang(l, persist) {
    if (!LANGS[l]) l = 'de';
    current = l;
    if (persist) { try { localStorage.setItem(KEY, l); } catch (e) { /* privater Modus */ } }
    if (!hasWin) return;
    document.documentElement.lang = l;
    apply(document);
    listeners.forEach(cb => { try { cb(l); } catch (e) { /* einzelne Seite darf nicht alles stoppen */ } });
  }

  // Sprachwahl: <nav aria-label="Sprache"> mit vier Schaltflächen; aktive Sprache aria-pressed=true
  function langSwitch(el, cb) {
    if (cb) listeners.push(cb);
    const nav = document.createElement('nav');
    nav.className = 'langs';
    const render = () => {
      nav.setAttribute('aria-label', t('lang.label', 'Sprache'));
      nav.replaceChildren(...Object.entries(LANGS).map(([code, name]) => {
        const b = document.createElement('button');
        b.type = 'button'; b.lang = code; b.textContent = name;
        b.setAttribute('aria-pressed', String(code === current));
        b.addEventListener('click', () => setLang(code, true));
        return b;
      }));
    };
    listeners.push(render);
    render();
    el.replaceChildren(nav);
  }

  if (hasWin) {
    let stored = '';
    try { stored = localStorage.getItem(KEY) || ''; } catch (e) { /* privater Modus */ }
    current = detect(stored, navigator.languages || [navigator.language]);
    window.psT = t; window.psApply = apply; window.psLang = () => current; window.psSetLang = setLang;
    window.psLangSwitch = langSwitch; window.psOnLang = (cb) => listeners.push(cb);
  }
  if (typeof module !== 'undefined') module.exports = { LANGS, DICT, detect, fill, t: (k, de, v) => fill(de, v) };
})();
