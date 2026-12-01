# Pépite

Trouve les pépites de tes vidéos. Logiciel de clipping gratuit qui tourne sur ton PC Windows : tu lui donnes une
vidéo longue (un fichier ou un lien YouTube, TikTok, Twitch), il trouve les meilleurs moments et la coupe en clips
verticaux 9:16 sous-titrés, prêts pour TikTok, Reels et YouTube Shorts. Aucun abonnement, aucun compte, aucune API payante.

## Installer (une seule fois)

1. Copie le dossier `Pepite` dans `C:\`.
2. Double-clique sur **`installer.bat`** (5 à 15 minutes, Internet nécessaire).
   Il installe Python si besoin, les librairies, le modèle de transcription, crée un raccourci **Pépite** sur le
   Bureau et autorise l'accès depuis ton téléphone (clique sur **Oui** si Windows le demande).

## Lancer

Double-clique sur **`Lancer_Pepite.bat`** (ou sur le raccourci Pépite du Bureau). La page s'ouvre dans le
navigateur. Laisse la fenêtre noire ouverte pendant que tu travailles.

Sur ton téléphone (même Wi-Fi) : sur la page d'accueil du PC, clique sur **Ouvrir sur mon téléphone** et scanne
le QR code.

## Utiliser

1. **Accueil** : descends jusqu'à **Importer la vidéo**. Choisis un fichier, glisse-le, ou colle un lien.
2. **Attente** : Pépite reçoit ou télécharge la vidéo.
3. **Réglages** : choisis le format (plein écran, split-screen, fond flou), les sous-titres, le nombre de clips
   et le montage. Pendant ce temps, Pépite écoute déjà la vidéo.
4. **Couper ma vidéo** : Pépite trouve les meilleurs moments et coupe les clips tout seul.
5. **Tes clips** : regarde-les, enregistre-les, ou modifie un clip puis clique sur **Refaire ce clip**.

Les clips sont aussi rangés sur le PC dans `sorties\nom de la vidéo\`, avec un `.txt` (description,
5 hashtags, crédit) et un `.srt` par clip.

## Vidéo d'une idée

Sur l'accueil, onglet **Vidéo d'une idée** :

1. Écris ton idée, ou colle le texte complet de ta voix off (40 mots ou plus).
2. Choisis la voix (Henri, Denise, Rémy ou Vivienne), la durée, le fond et le style des sous-titres.
3. Clique sur **Générer la vidéo** : Pépite fait la voix off, un fond animé par phrase avec un mouvement de caméra
   et une transition à chaque changement, les sous-titres, le titre d'accroche et la musique.

- Les voix Microsoft sont gratuites mais demandent Internet. Sans Internet, Pépite prend une voix de Windows.
- Pour qu'une **simple idée** suffise, ajoute ta clé **Gemini** gratuite (bouton « Clé Gemini ») : Gemini écrit
  le texte pour toi.
- Pour illustrer chaque phrase avec de **vraies vidéos** libres de droits, ajoute ta clé **Pexels** gratuite
  (bouton « Clé Pexels ») et choisis le fond « Vidéos d'illustration ».
- Les clés restent sur ton PC, dans `settings.json`.

| Raccourci (page des clips) | Action |
|---|---|
| Espace | lecture / pause |
| Flèche haut / bas | clip précédent / suivant |

## Les dossiers

| Dossier | À quoi il sert |
|---|---|
| `gameplay\` | tes vidéos de gameplay pour le split-screen (extrait au hasard, sans son) |
| `musique\` | tes musiques de fond libres de droits |
| `sorties\` | les clips terminés |
| `fonts\` | les polices des sous-titres (Inter, Montserrat, Manrope) |
| `ffmpeg\` | facultatif : mets-y `ffmpeg.exe` si Pépite dit que FFmpeg est introuvable |
| `logs\` | `pepite.log` : le détail des erreurs |

Tes derniers réglages sont gardés dans `settings.json`. Une vidéo n'est jamais transcrite deux fois : la
transcription est enregistrée à côté de la vidéo (`nomvideo.pepite.json`).

## Ce que fait Pépite

- **Transcription** : faster-whisper mot par mot, modèle rapide (small) ou précis (medium). Carte NVIDIA
  utilisée toute seule si elle est là, sinon le processeur.
- **Meilleurs moments** : clips de 25 à 60 s (réglable) qui commencent et finissent sur une phrase complète,
  score sur 100 (énergie, accroche des 3 premières secondes, mots forts, rythme, rires). Pour un lien YouTube,
  les passages que les spectateurs rejouent le plus comptent aussi.
- **Formats 9:16** : plein écran qui suit la personne qui parle, split-screen avec gameplay, fond flou.
- **Sous-titres animés** (Karaoké, Pop, Boîte, Gras impact, Sobre), placés hors des boutons de TikTok.
- **Montage** : titre d'accroche, coupe des blancs, zoom sur les mots forts, barre de progression, crédit,
  musique qui baisse quand la personne parle.
