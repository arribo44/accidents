# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versionnage sémantique.

## [1.4.0] – 2026-12-14

### Ajouté
- Fond de carte OpenStreetMap (rues, villes, routes) sous la carte des accidents (page « Carte et liste » et
  fiche d'un accident), jusqu'au niveau de la rue en zoomant. Les tuiles sont relayées et mises en cache par
  le serveur : la CSP reste fermée aux ressources externes. Points cerclés de blanc, lisibles sur le fond.
- Tableau de bord : boutons « Tout désélectionner » sous les listes des régions et des départements,
  « Tout décocher » dans chaque critère coché.

## [1.3.0] – 2026-12-13

### Ajouté
- Carte des accidents (page « Carte et liste » et fiche d'un accident) zoomable : molette (zoom autour du
  pointeur), glisser pour se déplacer, double-clic ou bouton ⟲ pour revenir au cadrage initial, boutons
  + et − pour le clavier et les écrans tactiles. Un clic sur un point ouvre toujours sa fiche, sauf à la fin
  d'un déplacement.

## [1.2.0] – 2026-12-13

### Ajouté
- Cartes de la Nouvelle-Calédonie, de la Polynésie française (cadrée sur les îles de la Société ; Tahiti et
  Moorea pour la carte par commune) et de Wallis-et-Futuna (île de Wallis), au tableau de bord et sur la page
  « Carte et liste ».
- Page « Carte et liste » : même dispositif que le tableau de bord, une icône par territoire (métropole et
  outre-mer), chaque carte sur fond de ses départements ou de ses communes. Les points sont chargés à
  l'ouverture de l'onglet (`/api/points/<territoire>.json`), 5 000 au plus par territoire.
- Fiche d'un accident d'outre-mer : carte sur fond des communes voisines.

### Modifié
- Contours d'outre-mer tirés du jeu « Contours administratifs » de data.gouv.fr (ODbL), en longitude /
  latitude, au lieu des tracés SVG déjà projetés : ils servent aussi de fond à la carte des accidents.
- Légendes des cartes au format des valeurs (une seule commune colorée affichait « 10,000000 »).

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
