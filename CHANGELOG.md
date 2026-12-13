# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versionnage sémantique.

## [1.1.0] – 2026-12-13

### Ajouté
- Tableau de bord : la carte s'ouvre sur la France métropolitaine ; une icône par territoire d'outre-mer
  (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte, Saint-Pierre-et-Miquelon, Saint-Barthélemy,
  Saint-Martin) affiche la carte de ses communes, sans recharger la page (lien `?territoire=…` sans JavaScript).

### Corrigé
- Cartes : les valeurs les plus faibles prenaient la teinte la plus pâle du dégradé, presque blanche dans
  les thèmes clairs, et ces départements semblaient sans données ; le dégradé commence désormais à une teinte
  visible et les zones hors sélection ou sans accident sont dessinées en gris neutre.

## [1.0.2] – 2026-12-13

### Retiré
- Page Téléchargements : plus de mention des fichiers du jeu non utilisés par le site (listes de véhicules
  immatriculés, bases agrégées 2005-2011) ni de leurs notices, car ils ne sont pas exploitables en l'état
  (identifiants sans lien direct avec le numéro d'accident, doublons des bases annuelles).

## [1.0.1] – 2026-12-13

### Modifié
- Thème par défaut : « Route de nuit » (au lieu de « Clair ») ; toujours modifiable avec `ACCIDENTS_THEME`,
  et le choix du visiteur reste mémorisé dans un cookie.

### Documentation
- Page Téléchargements et README : précision sur l'origine des données. Les sources sont uniquement les
  84 fichiers CSV officiels ; les fichiers Parquet et CSV compressés proposés sont produits par le site.

## [1.0.0] – 2026-12-13

Première release.

### Ajouté
- Téléchargement des fichiers BAAC 2005-2025 depuis data.gouv.fr (`DATAS/telecharger.py`, SHA-1 vérifié
  quand il est publié) et construction d'une base DuckDB harmonisée (`DATAS/create_duckdb.py`).
- Tableau de bord : indicateurs clés, évolution annuelle, saisonnalité, jour × heure, carte et classement
  des départements, conditions de l'accident.
- Page Victimes : modes de déplacement, gravité, catégorie d'usager, pyramide des âges, motif du déplacement.
- Carte des accidents géolocalisés, liste paginée et fiche détaillée de chaque accident.
- Page Téléchargements : fichiers harmonisés (Parquet, CSV gzip), export CSV de la sélection, fichiers
  officiels année par année avec leur état, documentation et citation.
- Explorateur des tables de la base.
- Quatre thèmes visuels ; pages d'erreur 404, 500 et 503 illustrées sur le thème de la route.
- Numéro de release affiché en bas à droite de chaque page.
