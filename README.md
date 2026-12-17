# Tableau de bord des accidents de la route en France

Version **1.4.0** · voir [CHANGELOG.md](CHANGELOG.md).

Application **Django** qui interroge une base **DuckDB** (lecture seule) construite à partir des
[bases de données annuelles des accidents corporels de la circulation routière](https://www.data.gouv.fr/datasets/53698f4ca3a729239d2036df/)
publiées par l'ONISR sur data.gouv.fr (2005-2025, fichiers BAAC). Architecture reprise de l'application
`../DELINQUANCE`.

## Aperçu

**Tableau de bord** : chiffres clés, évolution annuelle, gravité, statistiques par année.

![Tableau de bord](docs/captures/tableau-de-bord.png)

**Où ?** : carte de la France métropolitaine par département, icônes des territoires d'outre-mer,
classement des départements selon la mesure choisie.

![Carte par département et classement](docs/captures/carte-departements.png)

**Victimes** : mode de déplacement, gravité, catégorie d'usager, âge et sexe.

![Victimes](docs/captures/victimes.png)

**Carte et liste** : carte zoomable des accidents géolocalisés sur fond OpenStreetMap (ici Paris).

![Carte des accidents](docs/captures/carte-accidents.png)

**Fiche d'un accident** : circonstances, route, véhicules, usagers, localisation.

![Fiche d'un accident](docs/captures/fiche-accident.png)

**Téléchargements** : fichiers harmonisés (Parquet, CSV gzip), export de la sélection, fichiers officiels.

![Téléchargements](docs/captures/telechargements.png)

**Explorateur de la base** : toutes les tables et vues DuckDB, avec filtres et tris par colonne.

![Explorateur de la base](docs/captures/explorateur.png)

**Thèmes** : Route de nuit (par défaut), Clair, Panneau de chantier, Bleu institutionnel.

![Thème clair](docs/captures/theme-clair.png)

## Démarrage rapide

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Télécharge les 84 fichiers (SHA-1 vérifié), construit la base DuckDB et les fichiers à télécharger (~3 min)
.venv/bin/python DATAS/telecharger.py --construire

./run.sh            # développement : http://127.0.0.1:8000
```

## Pages

| URL | Contenu |
|---|---|
| `/` | Tableau de bord : accidents, tués, blessés, indice de gravité ; évolution annuelle ; mois, jour × heure ; carte de la France métropolitaine par département et, par une icône par territoire, cartes des communes d'outre-mer (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte, Saint-Pierre-et-Miquelon, Saint-Barthélemy, Saint-Martin, Nouvelle-Calédonie, Polynésie française, Wallis-et-Futuna) ; classement des départements (5 mesures) ; milieu, type de route, luminosité, météo, collision |
| `/victimes/` | Victimes par mode de déplacement (voiture, moto, vélo, EDP, piéton…), gravité, catégorie d'usager, âge et sexe, motif du déplacement |
| `/accidents/` | Carte zoomable (molette, glisser, double-clic, boutons + − ⟲) des accidents géolocalisés, avec les mêmes icônes par territoire (métropole et outre-mer ; 5 000 points au plus par territoire, les plus graves d'abord, chargés à l'ouverture de l'onglet par `/api/points/<territoire>.json`) et liste paginée |
| `/accidents/<n° à 12 chiffres>/` | Fiche d'un accident : circonstances, route, véhicules, usagers, position |
| `/telechargements/` | **Téléchargements** : fichiers harmonisés toutes années (Parquet, CSV gzip), export CSV de la sélection (accidents, usagers, véhicules, lieux), fichiers officiels année par année (liens data.gouv.fr, état par rapport à la base), documentation, citation |
| `/explorateur/` | Explorateur de toutes les tables et vues de la base |

Les filtres (années, régions, départements, milieu, type de route, luminosité, météo, gravité) sont dans
l'adresse : une vue se partage par simple lien. Quatre thèmes : Route de nuit (par défaut, modifiable avec
`ACCIDENTS_THEME`), Clair, Panneau de chantier, Bleu institutionnel ; le choix du visiteur est mémorisé dans un cookie. Les pages d'erreur 404 (« Route sans issue »), 500 (« Panne ») et 503 (« Travaux en
cours » ou « Embouteillage » si le calcul est trop long) sont illustrées sur le thème de la route ;
en développement, elles s'affichent sur `/_erreurs/404/`, `/_erreurs/500/`, `/_erreurs/503/?cause=delai`.

## Données

**Sources : uniquement les fichiers CSV officiels** (4 par année : caractéristiques, lieux, véhicules,
usagers, soit 84 fichiers pour 2005-2025) ; data.gouv.fr ne publie pas ce jeu en Parquet. Les fichiers
Parquet et CSV gzip proposés en téléchargement sont **produits par ce site** à partir de ces CSV :

```
data.gouv.fr (84 CSV) ──telecharger.py──> DATAS/BRUT/ ──create_duckdb.py──> DATAS/DUCKDB/accidents.duckdb  (base du site)
                                                                       └──> DATAS/EXPORTS/*.parquet, *.csv.gz (téléchargements)
```

- `DATAS/telecharger.py` lit le jeu sur l'API data.gouv.fr, retient pour chaque année les quatre fichiers
  (caractéristiques, lieux, véhicules, usagers), n'accepte que `https://static.data.gouv.fr`, vérifie le SHA-1
  publié (les fichiers 2024 n'en ont pas : l'empreinte est calculée et consignée) et ne retélécharge pas un
  fichier inchangé. Provenance : `DATAS/BRUT/sources.json`.
- `DATAS/create_duckdb.py` harmonise les formats successifs puis **substitue la base d'un coup** :
  - encodage Windows-1252 des anciens fichiers, séparateurs virgule / tabulation (2009) / point-virgule ;
  - département sur 3 caractères avant 2019 (`590` → `59`, `201` → `2A`), code commune INSEE reconstitué ;
  - coordonnées entières (÷ 100 000) avant 2019, à virgule ensuite ; hors de l'emprise du territoire : NULL ;
  - `-1` (non renseigné) → NULL ; `Accident_Id` (2022) → `num_acc` ; depuis 2023, plusieurs lieux par
    accident (le premier est repris dans `accidents`).
- Tables : `accidents`, `lieux`, `vehicules`, `usagers`, `departements`, `communes`, `nomenclatures`
  (libellés, `DATAS/nomenclatures.py`), `modes`, `fichiers_sources`, `metadonnees` ; vues avec libellés
  `accidents_libelles`, `usagers_libelles`, `vehicules_libelles`. Fichiers complets produits dans `DATAS/EXPORTS/`
  (Parquet et CSV gzip, avec codes et libellés).
- Fonds de carte (versionnés) : `DATAS/departements_france.geojson` (métropole) et
  `DATAS/contours_outre_mer.json` (communes d'outre-mer en longitude / latitude, icônes des territoires),
  produit par `DATAS/preparer_contours_outre_mer.py` à partir du jeu
  [Contours administratifs](https://www.data.gouv.fr/datasets/683424e996857155175d4f68/) de data.gouv.fr
  (communes, généralisation 100 m, © contributeurs du projet datagouv/contours-administratifs, licence
  [ODbL](https://opendatacommons.org/licenses/odbl/)). Cartes cadrées : Polynésie française sur les îles de
  la Société (tableau de bord : Tahiti et Moorea), Wallis-et-Futuna sur l'île de Wallis ; les accidents hors
  du cadre sont signalés sous la carte. Les données de ces collectivités du Pacifique commencent en 2019.
- Fond de carte des accidents (rues, villes) : tuiles [OpenStreetMap](https://www.openstreetmap.org/copyright)
  (© les contributeurs d'OpenStreetMap, licence ODbL) relayées par le serveur (`/tuiles/z/x/y.png`) et gardées
  dans `DATAS/TUILES/` (30 jours). Seules les tuiles qui recouvrent un territoire des données sont servies.
  `ACCIDENTS_TUILES_URL=` (vide) retire le fond.

À savoir : avant 2015, peu d'accidents sont géolocalisés (aucun en 2009) ; l'indicateur « blessé
hospitalisé » n'est plus labellisé depuis 2018 ; le recueil a changé en 2019 (catégories de véhicules,
équipements). Les totaux de tués sont contrôlés par les tests.

## Sécurité

Mêmes protections que l'application de référence : écoute sur `127.0.0.1`, `ALLOWED_HOSTS`, CSP stricte
sans script en ligne ni CDN ni ressource externe (les tuiles du fond de carte passent par le serveur :
le navigateur ne contacte aucun site tiers), DuckDB en lecture seule sans accès externe, requêtes paramétrées, filtres
validés contre la base, export en flux borné et neutralisé (injection CSV), limites de débit, fichiers
téléchargeables pris dans une liste fermée, secret dans `.secret_key` (600).

## Développement

```bash
.venv/bin/python manage.py test tests     # 39 tests
.venv/bin/ruff check .
```

Production : `DJANGO_ALLOWED_HOSTS=accidents.exemple.fr DJANGO_HTTPS=1 DJANGO_DERRIERE_PROXY=1 ./run.sh prod`
(variables `ACCIDENTS_*` : voir `config/settings.py`).

## Versions et releases

Le numéro de version suit le [versionnage sémantique](https://semver.org/lang/fr/) (MAJEUR.MINEUR.CORRECTIF).
Il est défini **à un seul endroit**, `version` dans `pyproject.toml` : `config/settings.py` le lit au démarrage
(`settings.VERSION`) et il est affiché en bas à droite de chaque page (« v1.0.0 »), y compris l'explorateur
et les pages d'erreur. Chaque release porte le tag git `vX.Y.Z` correspondant.

Publier une nouvelle release :

```bash
# 1. changer « version » dans pyproject.toml et la mention en tête de ce README, compléter CHANGELOG.md
.venv/bin/python manage.py test tests && .venv/bin/ruff check .
git commit -am "Release 1.1.0"
git tag -a v1.1.0 -m "Release 1.1.0"
```

## Licence

Données : Licence Ouverte / Open Licence (ONISR, ministère de l'Intérieur). Bibliothèques Vega : BSD-3-Clause.
