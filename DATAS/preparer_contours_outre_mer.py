"""Prépare DATAS/contours_outre_mer.json : contours des communes d'outre-mer et icônes des territoires.

Source des contours d'outre-mer : georef-svg.json (projet DELINQUANCE), tracés SVG déjà projetés
(coordonnées écran 0-200, axe y vers le bas), un fichier par territoire. Ils sont convertis en
GeoJSON « plan » affiché avec la projection identité de Vega. L'icône de la métropole est tirée
de DATAS/departements_france.geojson.

Usage : python DATAS/preparer_contours_outre_mer.py [chemin/vers/georef-svg.json]
Le fichier produit est versionné : ce script ne sert qu'à le régénérer.
"""

import json
import math
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
SOURCE_DEFAUT = ICI.parent.parent / "DELINQUANCE" / "DATAS" / "georef-svg.json"
SORTIE = ICI / "contours_outre_mer.json"

# Territoires disposant d'un fond de carte communal (ordre d'affichage des icônes)
TERRITOIRES = {
    "971": "Guadeloupe", "972": "Martinique", "973": "Guyane", "974": "La Réunion", "976": "Mayotte",
    "975": "Saint-Pierre-et-Miquelon", "977": "Saint-Barthélemy", "978": "Saint-Martin",
}
NOMBRE = re.compile(r"-?\d+(?:\.\d+)?")


def anneaux(d):
    """Tracé SVG limité à M (lignes implicites) et Z -> liste d'anneaux fermés [[x, y], …]"""
    resultat = []
    for morceau in re.split(r"[Mm]", d):
        valeurs = [round(float(v), 2) for v in NOMBRE.findall(morceau)]
        points = [[valeurs[i], valeurs[i + 1]] for i in range(0, len(valeurs) - 1, 2)]
        if len(points) >= 3:
            if points[0] != points[-1]:
                points.append(points[0])
            resultat.append(points)
    return resultat


def chemin_icone(polygones, taille=100.0, pas=1.0):
    """Anneaux (déjà en coordonnées plan) -> tracé SVG compact tenant dans un carré `taille`"""
    xs = [p[0] for anneau in polygones for p in anneau]
    ys = [p[1] for anneau in polygones for p in anneau]
    x0, y0 = min(xs), min(ys)
    echelle = taille / max(max(xs) - x0, max(ys) - y0)
    dx = (taille - (max(xs) - x0) * echelle) / 2
    dy = (taille - (max(ys) - y0) * echelle) / 2
    morceaux = []
    for anneau in polygones:
        points = []
        for x, y in anneau:
            p = (round((x - x0) * echelle + dx, 1), round((y - y0) * echelle + dy, 1))
            if not points or math.dist(p, points[-1]) >= pas:
                points.append(p)
        if len(points) >= 3:
            morceaux.append("M" + " ".join(f"{x:g} {y:g}" for x, y in points) + "Z")
    return "".join(morceaux)


def icone_metropole():
    import geopandas as gpd
    import shapely

    gdf = gpd.read_file(ICI / "departements_france.geojson")
    france = shapely.simplify(gdf.geometry.union_all(), 0.05)
    cos_lat = math.cos(math.radians(46.5))
    geometries = getattr(france, "geoms", [france])
    polygones = [[[x * cos_lat, -y] for x, y in g.exterior.coords] for g in geometries if g.area > 0.02]
    return chemin_icone(polygones)


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCE_DEFAUT
    entrees = json.loads(source.read_text(encoding="utf-8"))
    sortie = {"source": "georef-svg.json (DELINQUANCE) et departements_france.geojson",
              "icones": {"metropole": icone_metropole()}, "territoires": {}}
    for code, nom in TERRITOIRES.items():
        communes = [e for e in entrees if e.get("niveau") == "comm" and e.get("filename") == f"comm_{code}_text"]
        features = []
        for e in sorted(communes, key=lambda e: e["id"]):
            polygones = anneaux(e["d"])
            features.append({"type": "Feature", "properties": {"code": e["id"], "nom": e["data_name"]},
                             "geometry": {"type": "MultiPolygon", "coordinates": [[a] for a in polygones]}})
        tous = [a for f in features for (a,) in f["geometry"]["coordinates"]]
        sortie["territoires"][code] = {"nom": nom, "communes": features}
        sortie["icones"][code] = chemin_icone(tous)
        print(f"{code} {nom} : {len(features)} communes")
    SORTIE.write_text(json.dumps(sortie, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{SORTIE} : {SORTIE.stat().st_size // 1024} Ko")


if __name__ == "__main__":
    main()
