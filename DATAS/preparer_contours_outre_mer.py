"""Prépare DATAS/contours_outre_mer.json : contours des communes d'outre-mer et icônes des territoires.

Source : jeu « Contours administratifs » de data.gouv.fr (communes, généralisation 100 m, licence ODbL),
https://www.data.gouv.fr/datasets/683424e996857155175d4f68/ (projet datagouv/contours-administratifs).
Les contours sont en longitude / latitude (WGS 84) : ils servent aux cartes choroplèthes du tableau de
bord comme au fond de la carte des accidents. L'icône de la métropole vient de
DATAS/departements_france.geojson.

Usage : python DATAS/preparer_contours_outre_mer.py [communes-100m.geojson[.gz]]
Sans argument, le fichier est téléchargé depuis l'adresse officielle. Le fichier produit est versionné :
ce script ne sert qu'à le régénérer (nouveau millésime des contours, nouveau territoire…).
"""

import gzip
import json
import math
import sys
import tempfile
import urllib.request
from pathlib import Path

import geopandas as gpd
import shapely

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "contours_outre_mer.json"
URL_SOURCE = "https://contours-administratifs.s3.rbx.io.cloud.ovh.net/2026/geojson/communes-100m.geojson.gz"
PAGE_SOURCE = "https://www.data.gouv.fr/datasets/683424e996857155175d4f68/"

# Territoires (ordre d'affichage des icônes). « cadre » : emprise de la carte [lon min, lat min, lon max,
# lat max] quand le territoire est trop étendu pour une seule carte lisible ; les communes et accidents
# situés hors du cadre sont signalés sous la carte. « zoom » : cadre plus étroit de la carte par commune
# du tableau de bord (à défaut, le cadre), auquel les contours sont découpés (îlots lointains rattachés à
# une commune du cadre : Maiao, Mehetia…).
TERRITOIRES = {
    "971": {"nom": "Guadeloupe"},
    "972": {"nom": "Martinique"},
    "973": {"nom": "Guyane"},
    "974": {"nom": "La Réunion"},
    "976": {"nom": "Mayotte"},
    "975": {"nom": "Saint-Pierre-et-Miquelon"},
    "977": {"nom": "Saint-Barthélemy"},
    "978": {"nom": "Saint-Martin"},
    "988": {"nom": "Nouvelle-Calédonie"},
    "987": {"nom": "Polynésie française", "court": "Polynésie",
            "cadre": [-152.5, -18.0, -148.5, -16.0], "nom_cadre": "îles de la Société",
            "hors_cadre": "Tuamotu, Marquises, Australes et Gambier",
            # Carte par commune (plus étroite) : à l'échelle de la Société, les communes seraient illisibles
            "zoom": [-150.0, -17.95, -149.1, -17.4], "nom_zoom": "Tahiti et Moorea",
            "hors_zoom": "îles Sous-le-Vent, Tuamotu, Marquises, Australes et Gambier"},
    "986": {"nom": "Wallis-et-Futuna", "cadre": [-176.4, -13.5, -176.0, -13.1], "nom_cadre": "île de Wallis",
            "hors_cadre": "Futuna et Alofi"},
}
SIMPLIFICATION = 0.0004  # degrés (~40 m) : tolérance minimale (petites îles)
PRECISION = 0.0005


def lire_source(chemin):
    if chemin is None:
        dossier = Path(tempfile.mkdtemp(prefix="contours-"))
        chemin = dossier / "communes-100m.geojson.gz"
        print(f"Téléchargement de {URL_SOURCE}")
        urllib.request.urlretrieve(URL_SOURCE, chemin)  # noqa: S310 (adresse fixe en https)
    chemin = Path(chemin)
    ouvrir = gzip.open if chemin.suffix == ".gz" else open
    with ouvrir(chemin, "rt", encoding="utf-8") as fichier:
        donnees = json.load(fichier)
    garder = [f for f in donnees["features"] if f["properties"]["code"][:3] in TERRITOIRES]
    return gpd.GeoDataFrame.from_features(garder, crs=4326)


def dans_cadre(geometrie, cadre):
    if not cadre:
        return True
    point = geometrie.representative_point()
    return cadre[0] <= point.x <= cadre[2] and cadre[1] <= point.y <= cadre[3]


def surfaces(geometrie):
    """Polygones seuls (la réparation peut laisser des lignes ou des points résiduels)"""
    morceaux = [p for p in shapely.get_parts(geometrie) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.MultiPolygon([q for p in morceaux for q in polygones(p)])


def polygones(geometrie):
    return list(getattr(geometrie, "geoms", [geometrie]))


def chemin_icone(anneaux, taille=100.0, pas=1.2):
    """Anneaux en coordonnées plan (y vers le bas) -> tracé SVG compact tenant dans un carré `taille`"""
    xs = [x for anneau in anneaux for x, _ in anneau]
    ys = [y for anneau in anneaux for _, y in anneau]
    x0, y0 = min(xs), min(ys)
    echelle = taille / max(max(xs) - x0, max(ys) - y0)
    dx, dy = (taille - (max(xs) - x0) * echelle) / 2, (taille - (max(ys) - y0) * echelle) / 2
    morceaux = []
    for anneau in anneaux:
        points = []
        for x, y in anneau:
            p = (round((x - x0) * echelle + dx, 1), round((y - y0) * echelle + dy, 1))
            if not points or math.dist(p, points[-1]) >= pas:
                points.append(p)
        if len(points) >= 3:
            morceaux.append("M" + " ".join(f"{x:g} {y:g}" for x, y in points) + "Z")
    return "".join(morceaux)


def icone(geometrie, rayon=1.2, part_min=0.01):
    """Silhouette : île principale et îles proches assez grandes (sinon l'icône d'un archipel étendu
    ne serait qu'un semis de points)"""
    morceaux = sorted(polygones(geometrie), key=lambda p: p.area, reverse=True)
    principale = morceaux[0]
    centre = principale.centroid
    gardes = [p for p in morceaux
              if p.area >= part_min * principale.area and p.centroid.distance(centre) <= rayon]
    cos_lat = math.cos(math.radians(centre.y))
    tolerance = math.sqrt(principale.area) / 150  # relative à la taille de l'île principale
    simplifie = [shapely.simplify(p, tolerance) for p in gardes]
    anneaux = [[(x * cos_lat, -y) for x, y in p.exterior.coords] for p in simplifie if not p.is_empty]
    return chemin_icone(anneaux)


def icone_metropole():
    gdf = gpd.read_file(ICI / "departements_france.geojson")
    france = shapely.simplify(gdf.geometry.union_all(), 0.05)
    cos_lat = math.cos(math.radians(46.5))
    anneaux = [[(x * cos_lat, -y) for x, y in g.exterior.coords] for g in polygones(france) if g.area > 0.02]
    return chemin_icone(anneaux)


def geometrie(g):
    brut = shapely.geometry.mapping(g)
    return {"type": brut["type"], "coordinates": arrondir(brut["coordinates"])}


def arrondir(valeur):
    """Coordonnées arrondies (le JSON garderait sinon des décimales parasites)"""
    if isinstance(valeur, (list, tuple)):
        return [arrondir(v) for v in valeur]
    return round(valeur, 4)


def main():
    gdf = lire_source(sys.argv[1] if len(sys.argv) > 1 else None)
    # Arrondi point par point (le mode par défaut échoue sur certains atolls), puis géométries réparées
    # Tolérance de simplification proportionnelle à l'emprise affichée du territoire : chaque carte a
    # la même largeur à l'écran, un grand territoire n'a donc pas besoin de plus de détail qu'une île.
    tolerances = {}
    for code, infos in TERRITOIRES.items():
        x0, y0, x1, y1 = infos.get("cadre") or gdf[gdf["code"].str[:3] == code].total_bounds
        tolerances[code] = max(SIMPLIFICATION, math.hypot(x1 - x0, y1 - y0) / 1200)
    # Communes hors du cadre : seulement en fond de la fiche d'un accident, contours plus grossiers
    simplifiees = [g.simplify(tolerances[c[:3]] * (1 if dans_cadre(g, TERRITOIRES[c[:3]].get("cadre")) else 3),
                              preserve_topology=True) for c, g in zip(gdf["code"], gdf.geometry, strict=True)]
    reparees = shapely.make_valid(shapely.set_precision(simplifiees, PRECISION, mode="pointwise"))
    gdf["geometry"] = [surfaces(g) for g in reparees]
    sortie = {"source": PAGE_SOURCE, "licence": "ODbL", "icones": {"metropole": icone_metropole()},
              "territoires": {}}
    for code, infos in TERRITOIRES.items():
        sous = gdf[gdf["code"].str[:3] == code].sort_values("code")
        cadre = infos.get("cadre")
        features = [{"type": "Feature",
                     "properties": {"code": ligne.code, "nom": ligne.nom, "cadre": dans_cadre(ligne.geometry, cadre),
                                    "zoom": dans_cadre(ligne.geometry, infos.get("zoom", cadre))},
                     "geometry": geometrie(ligne.geometry)} for ligne in sous.itertuples()]
        sortie["territoires"][code] = {**infos, "court": infos.get("court", infos["nom"]), "communes": features}
        visibles = sous[[f["properties"]["cadre"] for f in features]]
        sortie["icones"][code] = icone(visibles.geometry.union_all())
        print(f"{code} {infos['nom']} : {len(features)} communes, dont {len(visibles)} dans le cadre")
    texte = json.dumps(sortie, ensure_ascii=False, separators=(",", ":"))
    SORTIE.write_text(texte, encoding="utf-8")
    print(f"{SORTIE} : {SORTIE.stat().st_size // 1024} Ko")


if __name__ == "__main__":
    main()
