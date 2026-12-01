# Recon : Remakeit (web) — méthode Replica

Objet : ce que fait Remakeit, pour que Pépite fasse le même travail (fonctions et parcours, pas son code,
son logo ni ses textes).
Pour : l'usage personnel du propriétaire de Pépite.
Date : 2026-12-01

Limite importante : remakeit.io et les sites d'avis sont bloqués depuis l'espace de travail de Claude.
Les sources 1 à 6 sont lues à travers des résumés de moteur de recherche, pas sur les pages elles-mêmes.
Rien n'est inventé : quand une information manque, elle est marquée « inconnu ».

## Sources

| # | source | URL | ce qu'elle dit |
| --- | --- | --- | --- |
| 1 | fiche There's An AI For That | https://theresanaiforthat.com/ai/remakeit/ | vidéo YouTube vers clips TikTok, synthèse vocale, analyse pour choisir les meilleurs passages, texte et hashtags modifiables après |
| 2 | fiche AIGearBase | https://aigearbase.com/tool/remakeit | offre gratuite, payant dès 22 €/mois (600 crédits, 10 par vidéo, 120 voix), « de l'idée à la vidéo en 3 clics » |
| 3 | fiche WebCatalog | https://webcatalog.io/en/apps/remakeit | images, texte et vidéos longues vers clips, montage automatique, animations, transitions de caméra |
| 4 | site officiel (titre et résumé de recherche) | https://remakeit.io/ | « Create viral videos that generate revenue, automatically » ; lien YouTube ou consigne vers vidéo prête, voix off IA, musique, sous-titres |
| 5 | article Passion Digitale (titre) | https://passion-digitale.fr/remakeit-io-tiktoks-viraux-monetisables-en-2-clics/ | « TikToks viraux et monétisables en 2 clics » |
| 6 | Trustpilot (résumé de recherche) | https://www.trustpilot.com/review/remakeit.io | note moyenne 1,8/5 ; plaintes : débits automatiques, remboursements refusés |
| C | captures d'écran envoyées par l'utilisateur dans la conversation | — | accueil : onglets vidéo / idée, champ de lien avec bouton Créer, pastilles voix, durée, fond, format 9:16 |

## Boucle principale

Coller un lien YouTube (ou écrire une idée) et récupérer une vidéo verticale montée, avec voix off et
sous-titres, prête à poster sur TikTok.

## Écrans (connus par les captures et les fiches)

| ID | écran | rôle | éléments | états vus |
| --- | --- | --- | --- | --- |
| S01 | accueil | lancer une création | onglets vidéo / idée, champ de lien, bouton Créer, pastilles de réglages | rempli |
| S02 | création en cours | attendre | inconnu | inconnu |
| S03 | vidéo finie | regarder, modifier le texte et les hashtags, télécharger | inconnu en détail | inconnu |
| S04 | prix | choisir une offre à crédits | inconnu en détail | inconnu |

## Parcours

```
F01 Clips depuis une vidéo YouTube
    S01 coller le lien -> Créer -> S02 -> S03 télécharger
    clics : 2 à 3 (sources 2 et 5)
F02 Vidéo depuis une idée
    S01 onglet idée -> écrire l'idée -> pastilles voix, durée, fond -> Créer -> S02 -> S03
```

## Modèle de données (déduit)

```
Vidéo   source (lien | idée | images), voix, durée, fond, format, texte, hashtags, état
        preuve : captures, sources 1 et 3   confiance : moyenne
Compte  crédits restants, offre            preuve : source 2   confiance : moyenne
```

## Grille de fonctions

Voir `features.csv` : 7 indispensables, 9 importantes, 4 secondaires (dont 2 laissées de côté exprès),
plus 10 fonctions que Pépite a en plus. Score : voir `parity.md`.

## Hors champ (volontairement)

- Comptes, abonnements et crédits : Pépite reste local, gratuit et sans compte.
- La bibliothèque de musiques et de voix de Remakeit : contenu sous licence, Pépite utilise des outils gratuits.

## Taille

Écrans 4, parcours 2. Partie difficile : écrire un script à partir d'une idée sans IA payante
(il faut une IA de texte : clé Gemini gratuite, ou le texte écrit par l'utilisateur). Taille : M.
