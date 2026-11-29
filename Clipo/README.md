# Clipo

Outil de clipping local pour PC Windows, 100 % gratuit : tu lui donnes une vidéo longue, il te propose ses
10 meilleurs moments et exporte des clips verticaux 9:16 sous-titrés pour TikTok et YouTube Shorts.
Aucun abonnement, aucun compte, aucune API payante : tout tourne sur ton PC.

## Installer (une seule fois)

1. Copie le dossier `Clipo` où tu veux, par exemple dans `C:\`.
2. Double-clique sur **`installer.bat`** (5 à 15 minutes, Internet nécessaire).
   Il installe Python si besoin, les librairies, le modèle de transcription et crée un raccourci
   **Clipo** sur le Bureau.

## Lancer

Double-clique sur **`Lancer_Clipo.bat`** (ou sur le raccourci Clipo du Bureau). L'interface s'ouvre dans
le navigateur. Laisse la fenêtre noire ouverte pendant que tu travailles.

## Utiliser

1. Glisse tes vidéos dans la fenêtre, ou clique sur **Choisir une vidéo** (MP4, MOV, MKV, WEBM).
   Tu peux en ajouter plusieurs : elles sont traitées l'une après l'autre.
2. Clipo transcrit la vidéo, puis propose les 10 meilleurs moments, classés par score sur 100.
3. Pour chaque clip, tu peux le cocher ou le décocher, ajuster le début et la fin, le renommer, choisir son
   format, régler les sous-titres et corriger un mot mal transcrit.
4. Clique sur **Aperçu 5 s** pour voir le vrai rendu en quelques secondes.
5. Clique sur **Exporter** : les clips cochés sont créés dans `sorties\nom de la vidéo\`.

| Raccourci | Action |
|---|---|
| Espace | lecture / pause |
| Flèche haut / bas | clip précédent / suivant |
| Entrée | cocher / décocher le clip |

## Les dossiers

| Dossier | À quoi il sert |
|---|---|
| `gameplay\` | tes vidéos de gameplay pour le split-screen (extrait au hasard, sans son) |
| `musique\` | tes musiques de fond libres de droits |
| `sorties\` | les clips exportés : `clip01_karaoke.mp4`, avec un `.txt` (description, 5 hashtags, crédit) et un `.srt` |
| `fonts\` | les polices des sous-titres (Inter, Montserrat, Manrope) |
| `ffmpeg\` | facultatif : mets-y `ffmpeg.exe` si Clipo dit que FFmpeg est introuvable |
| `logs\` | `clipo.log` : le détail des erreurs |

Tes derniers réglages sont gardés dans `settings.json`. Chaque transcription est enregistrée à côté de la
vidéo (`nomvideo.clipo.json`) : la même vidéo n'est jamais transcrite deux fois.

## Ce que fait Clipo

- **Transcription** : faster-whisper, horodatage mot par mot, filtre VAD. Modèle *small* (rapide) ou
  *medium* (précis), langue automatique ou français. Carte NVIDIA utilisée toute seule si elle est présente
  (CUDA float16), sinon le processeur (int8).
- **Meilleurs moments** : segments de 25 à 60 s (réglable) qui commencent et finissent sur une phrase
  complète. Score sur 100 : énergie et pics de volume (25 %), force des 3 premières secondes (25 %),
  mots forts (20 %), débit et peu de blancs (15 %), rires et réactions (15 %). Si la phrase la plus forte
  arrive 2 à 5 s après le début, le clip commence sur elle. Aucun chevauchement.
- **Formats 9:16 (1080 × 1920, 30 images/s)** : plein écran avec suivi du visage qui parle,
  split-screen avec gameplay (50/50 ou 60/40), fond flou (zoom 100 à 130 %).
- **Sous-titres animés** en fichiers `.ass` incrustés par FFmpeg (libass) : Karaoké, Pop, Boîte,
  Gras impact, Sobre. 28 caractères maximum par ligne et zones de sécurité TikTok respectées
  (250 px libres en bas, 150 px à droite).
- **Bonus** : accroche en haut pendant 3 s, jump cuts (blancs de plus de 0,6 s), zoom punch sur les mots
  forts, barre de progression, crédit créateur, musique de fond qui baisse quand la personne parle.
- **Export** : H.264 (CRF 20, NVENC si carte NVIDIA, sinon libx264 veryfast), son AAC 192k normalisé.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `clipo/transcription.py` | faster-whisper, cache des transcriptions |
| `clipo/scoring.py` | analyse audio, phrases, score et choix des meilleurs moments |
| `clipo/recadrage.py` | visages (YuNet + MediaPipe), suivi de la personne qui parle, split-screen, fond flou |
| `clipo/soustitres.py` | fichiers `.ass` : 5 styles, accroche, crédit, barre de progression |
| `clipo/rendu.py` | rendu d'un clip et aperçu de 5 s |
| `clipo/montage.py` | jump cuts, zoom punch, son (normalisation, musique) |
| `clipo/pipeline.py` | enchaînement analyse → aperçu → export |
| `clipo/jobs.py` | file d'attente (analyse, export, aperçus en parallèle) |
| `clipo/server.py` + `web/` | l'interface |
