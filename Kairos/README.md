<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/kairos-logo-blanc.svg">
    <img src="assets/logo/kairos-logo.svg" alt="Kairos" height="64">
  </picture>
</p>

# Kairos

*Kairos : en grec, « le bon moment ».*

**Une vidéo longue → au moins 7 clips verticaux prêts à poster** sur TikTok, Reels et Shorts.
Colle un lien YouTube : Kairos télécharge la vidéo, trouve les meilleurs moments et les découpe pour toi.
Chaque clip a des sous-titres animés mot à mot, un titre d'accroche, une description et des hashtags.

100 % gratuit, sans abonnement, sans API payante. Tout tourne sur ton PC Windows. Tu le pilotes aussi depuis ton téléphone.

---

## Installation (une seule fois)

1. Télécharge ce dossier (bouton vert **Code → Download ZIP** sur GitHub), puis fais clic droit → **Extraire tout**.
2. Ouvre le dossier `Kairos` et double-clique sur **`installer.bat`**.
   - Si Python n'est pas installé, l'installateur l'installe tout seul (Python 3.12).
   - Si Windows affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires → Exécuter quand même**.
   - À la fin, Windows demande une autorisation (pare-feu) : clique sur **Oui**. C'est ce qui permet au téléphone d'ouvrir l'app.
3. C'est fini. Un raccourci **Kairos** apparaît sur le Bureau.

Il faut Internet pendant l'installation (environ 1 à 2 Go à télécharger, et 1 Go de plus avec une carte NVIDIA).

## Lancer Kairos

Double-clique sur **`lancer.bat`** (ou sur le raccourci du Bureau). Le navigateur s'ouvre tout seul sur l'application.
**Laisse la fenêtre noire ouverte** : c'est elle qui fait le travail. Pour arrêter Kairos, ferme cette fenêtre.

### Sur ton téléphone

1. Le téléphone doit être sur le **même Wi-Fi** que le PC.
2. Sur le PC, clique sur **Ouvrir sur le téléphone** (en bas de la barre de gauche) : un QR code s'affiche.
3. Scanne-le avec l'appareil photo du téléphone. C'est tout.
4. Astuce : dans le navigateur du téléphone, choisis « Ajouter à l'écran d'accueil » pour l'ouvrir comme une appli.

Le lien du QR code contient une clé secrète : personne d'autre sur le Wi-Fi ne peut utiliser ton Kairos sans elle.

## Utilisation

1. **Colle un lien** (YouTube, TikTok, Twitch, Kick, X, Instagram…) ou **envoie une vidéo** depuis ton PC ou ta galerie.
   Tu peux coller plusieurs liens, un par ligne : ils passent en file d'attente.
2. Choisis le **nombre de clips** (7 à 30) et leur **durée** (15 à 90 s, 45 s par défaut).
3. Choisis le **recadrage 9:16** :
   - **Visage qui parle** : la caméra suit la personne qui parle et change de plan quand quelqu'un d'autre prend la parole.
   - **Fond flou** : toute l'image au centre, une version floutée derrière.
   - **Écran partagé** : le jeu en haut, la caméra du streamer en bas (position trouvée automatiquement, ou à choisir).
   - **Centré** : recadrage simple au milieu.
4. Choisis le **style des sous-titres** (7 styles : Impact, Surligné, Karaoké, Comic, Néon, Minimal, Boîte), la couleur, la taille, la position, les emojis…
5. Clique sur **Lancer**. Tu peux fermer la page : le travail continue sur le PC.

### Vidéo depuis une idée (nouveau)
Sur l'accueil, choisis **« Vidéo d'une idée »** :
- écris une idée courte (« 3 erreurs d'argent à éviter à 20 ans ») : Kairos écrit le script avec Gemini (clé gratuite dans Réglages) ;
- ou colle directement ton texte de voix off (40 mots ou plus) : aucune clé nécessaire.

Kairos crée alors une vidéo 9:16 complète : voix off (4 voix françaises gratuites de Microsoft, ou les voix de Windows sans Internet),
fond animé avec un emoji par scène ou vidéos d'illustration libres de droits (clé Pexels gratuite dans Réglages),
sous-titres mot par mot, accroche, zooms, sons, ta musique et ton logo, titre, description, hashtags et couverture.

### Montage automatique (réglable dans « Montage et effets »)
- **Coupe des blancs et des « euh »** : les silences et les hésitations disparaissent, le rythme devient nerveux.
- **Zooms dynamiques** : zoom sur les mots forts et à chaque coupe, comme les clips pros sur TikTok.
- **Effets sonores** : un « whoosh » au début et un « pop » sur les mots forts (sons créés par Kairos, sans droits d'auteur).
- **Musique de fond** : ajoute ta musique dans Réglages → Habillage ; son volume baisse tout seul quand quelqu'un parle.
- **Ton logo** en filigrane, dans le coin de ton choix (Réglages → Habillage).
- **Couverture** : une image d'accroche (grand titre sur une image du clip) à choisir comme couverture sur TikTok et Reels.
- **3 titres au choix** pour chaque clip.

Quand c'est prêt, chaque clip affiche son **score viral (0 à 100)** et le détail du calcul. Tu peux :
- le regarder, le **télécharger**, **copier la description et les hashtags** en un clic ;
- **corriger le texte** des sous-titres (le minutage est gardé), changer le style, le recadrage, avancer ou reculer le début et la fin, puis **recréer le clip** ;
- **tout télécharger** en ZIP (vidéos + sous-titres .srt + couvertures + descriptions) ;
- **refaire la sélection** avec d'autres réglages, sans refaire la transcription.

## Comment Kairos choisit les moments

1. **Moments les plus revus (YouTube)** : pour les vidéos YouTube assez vues, Kairos récupère la courbe
   « Moments les plus revus » (les passages que les spectateurs rejouent le plus). Ces passages deviennent
   prioritaires : c'est le signal le plus fiable de ce qui plaît vraiment. La courbe s'affiche en bleu sur la
   timeline du projet. Si YouTube n'en fournit pas (vidéo trop récente ou peu vue), Kairos te le dit et classe
   avec les critères suivants.
1. **Transcription mot par mot** avec faster-whisper (langue détectée automatiquement). Trois modèles :
   Rapide (base), Équilibré (small, par défaut) et Précis (large-v3-turbo, conseillé avec une carte NVIDIA).
2. **Analyse du son** : pics d'énergie, cris, rires, réactions (son fort sans paroles), débit de parole.
3. **Analyse du texte** : questions, chiffres, punchlines, révélations, phrases qui s'adressent au spectateur, mots de remplissage pénalisés.
4. **Changements de scène** et mouvement à l'image (calculés sur les meilleurs passages).
5. **Score viral 0-100** : moments les plus revus (30 % du score quand la courbe existe), accroche des premières secondes, énergie, émotion, phrases fortes, rythme, fin de phrase propre.
6. Chaque clip **commence au début d'une phrase** et **finit sur une phrase complète**, jamais au milieu. **Aucun chevauchement** entre les clips.
   Si la vidéo est trop courte pour 7 clips de la durée demandée, Kairos raccourcit les clips pour en sortir 7 quand même (et te le dit).

### Option : Gemini (gratuit)

L'app marche à 100 % sans clé. Avec une clé gratuite Google Gemini, l'IA donne en plus son avis sur les moments présélectionnés et écrit les titres, les accroches et les descriptions.
Crée ta clé sur **aistudio.google.com** (« Get API key »), puis colle-la dans **Réglages**. Si Gemini ne répond pas ou si le quota est atteint, Kairos continue en mode local.

## Carte graphique

Kairos détecte tout seul ce qui est disponible :
- **Transcription** : carte NVIDIA (CUDA) si présente, sinon le processeur.
- **Encodage vidéo** : NVIDIA (NVENC), Intel (Quick Sync) ou AMD (AMF) si présent, sinon le processeur.

Le matériel utilisé s'affiche en haut de l'interface et dans **Réglages**. Sans carte graphique, tout marche, juste plus lentement. Prends la transcription « Rapide » sur un petit PC.

## Problèmes fréquents

| Problème | Solution |
|---|---|
| Le téléphone n'arrive pas à ouvrir la page | Même Wi-Fi que le PC ? Relance `installer.bat` et accepte la demande d'autorisation (pare-feu). Sur certains Wi-Fi publics ou d'invités, les appareils ne peuvent pas se voir entre eux. |
| YouTube dit « confirme que tu n'es pas un robot » | Dans **Réglages → Cookies du navigateur**, choisis Firefox (connecte-toi à YouTube dans Firefox). |
| « Le site a refusé le téléchargement » | Ferme Kairos et relance `lancer.bat` : ça met à jour le téléchargeur (yt-dlp). |
| C'est lent | Transcription « Rapide », qualité 720p ou 1080p, et limite l'analyse à un passage (Réglages avancés → « Analyser à partir de / jusqu'à »). |
| Le live est encore en cours | Attends la fin du live, puis colle le lien de la rediffusion. |
| Plus de place sur le disque | Sur la page d'un projet terminé : **Libérer de l'espace** (supprime la vidéo source, garde les clips) ou **Supprimer**. |

Les projets sont rangés dans `Kairos\data\projets` (un dossier par vidéo).

## Contenu du dossier

```
Kairos/
├── installer.bat        installation en 1 clic
├── lancer.bat           démarre l'app et ouvre le navigateur
├── requirements.txt     librairies Python
├── kairos/           le moteur (FastAPI + pipeline)
│   ├── download.py      téléchargement (yt-dlp)
│   ├── transcribe.py    transcription mot par mot (faster-whisper)
│   ├── analysis.py      énergie, rires, cris, phrases fortes, scènes
│   ├── selection.py     score viral et choix des moments
│   ├── reframe.py       suivi du visage, fond flou, écran partagé
│   ├── captions.py      sous-titres animés
│   ├── render.py        montage et encodage (GPU si possible)
│   ├── metadata.py      titres, descriptions, hashtags
│   └── gemini.py        option Gemini
├── web/                 l'interface (fonctionne aussi sur téléphone)
├── assets/              polices et emojis
└── models/              détection de visage
```

## Licences

- Polices des sous-titres Poppins, Anton, Bangers, Bebas Neue : SIL Open Font License (`assets/fonts`).
- Polices de l'interface Geist et Geist Mono : SIL Open Font License (`web/fonts`).
- Emojis : Twemoji, CC-BY 4.0 (`assets/emojis/LICENCE.txt`).
- Détection de visage : YuNet (OpenCV Zoo, MIT) et MediaPipe (Google, Apache 2.0).
- Transcription : faster-whisper / Whisper (MIT). Téléchargement : yt-dlp (Unlicense). FFmpeg fourni par imageio-ffmpeg.

Respecte les droits des vidéos que tu clippes : utilise Kairos pour tes propres contenus ou pour des campagnes de clipping qui l'autorisent.
