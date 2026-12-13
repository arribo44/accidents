#!/usr/bin/env python3
"""
Télécharge depuis data.gouv.fr les bases annuelles des accidents corporels de la
circulation routière (BAAC, ONISR) : pour chaque année, les quatre fichiers
caractéristiques, lieux, véhicules et usagers.

    DATAS/BRUT/<année>/<rubrique>.csv     fichiers bruts, tels que publiés
    DATAS/BRUT/sources.json               provenance (ressource, URL, date, SHA-1)

Sécurité :
- seules des URL https://static.data.gouv.fr sont acceptées ;
- le SHA-1 publié par data.gouv.fr est vérifié quand il existe (quelques fichiers
  récents n'en ont pas : leur empreinte est alors calculée et consignée) ;
- chaque fichier est écrit sous un nom temporaire puis renommé une fois vérifié ;
- un fichier déjà présent, identique à la ressource publiée, n'est pas retéléchargé.

Usage :
    python DATAS/telecharger.py [--construire] [--annees 2023 2024 ...]
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

DATA_DIR = Path(__file__).resolve().parent
BRUT_DIR = DATA_DIR / "BRUT"
MANIFESTE = BRUT_DIR / "sources.json"
API = "https://www.data.gouv.fr/api/1"
DATASET_ID = "53698f4ca3a729239d2036df"
HOTES_AUTORISES = {"static.data.gouv.fr"}
TAILLE_MAX = 200 * 1024 * 1024
ENTETES = {"User-Agent": "dashboard-accidents (script de téléchargement)"}
RUBRIQUES = ("caracteristiques", "lieux", "vehicules", "usagers")

# « caracteristiques_2016.csv », « carcteristiques-2022.csv », « Caract_2025.csv », « Usagers_2024.csv »…
# Les listes de véhicules immatriculés (« vehicules-immatricules-baac-2023.csv ») ne correspondent pas.
MOTIF_TITRE = re.compile(r"^(?P<rubrique>caract\w*|carcteristiques|lieux|vehicules|usagers)[-_](?P<annee>20\d\d)\.csv$",
                         re.IGNORECASE)


def sha1(chemin):
    # data.gouv.fr ne publie que des SHA-1 : c'est l'empreinte disponible pour vérifier l'intégrité
    h = hashlib.sha1(usedforsecurity=False)
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def rubrique_de(titre):
    m = MOTIF_TITRE.match(titre.strip())
    if not m:
        return None
    rubrique = m["rubrique"].lower()
    if rubrique.startswith(("caract", "carct")):
        rubrique = "caracteristiques"
    return int(m["annee"]), rubrique


def choisir_ressources(ressources):
    """{(année, rubrique): ressource}, la plus récente en cas de doublon"""
    choix = {}
    for r in ressources:
        cle = rubrique_de(r.get("title") or "")
        if not cle or (r.get("format") or "").lower() != "csv":
            continue
        if cle not in choix or (r.get("last_modified") or "") > (choix[cle].get("last_modified") or ""):
            choix[cle] = r
    return choix


def telecharger(ressource, cible, deja):
    """Télécharge la ressource vers `cible` ; renvoie l'entrée du manifeste"""
    url = ressource["url"]
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in HOTES_AUTORISES:
        sys.exit(f"URL refusée (hôte non autorisé) : {url}")
    checksum = ressource.get("checksum") or {}
    attendu = checksum.get("value") if checksum.get("type") == "sha1" else None
    entree = {
        "resource_id": ressource["id"], "titre": ressource["title"].strip(), "url": url,
        "last_modified": ressource.get("last_modified"), "sha1_publie": attendu,
        "fichier": str(cible.relative_to(DATA_DIR)),
    }

    # Déjà présent et identique (même ressource, même date, même empreinte) ?
    if cible.exists() and deja and deja.get("resource_id") == entree["resource_id"] \
            and deja.get("last_modified") == entree["last_modified"]:
        empreinte = sha1(cible)
        if empreinte == deja.get("sha1") and (not attendu or empreinte == attendu):
            return {**entree, "sha1": empreinte, "taille": cible.stat().st_size}, False

    cible.parent.mkdir(parents=True, exist_ok=True)
    temporaire = cible.with_name(cible.name + ".part")
    h = hashlib.sha1(usedforsecurity=False)
    taille = 0
    with requests.get(url, stream=True, timeout=(10, 120), headers=ENTETES) as r:
        r.raise_for_status()
        with open(temporaire, "wb") as f:
            for bloc in r.iter_content(1 << 20):
                taille += len(bloc)
                if taille > TAILLE_MAX:
                    temporaire.unlink(missing_ok=True)
                    sys.exit(f"{url} : fichier anormalement volumineux, téléchargement interrompu")
                h.update(bloc)
                f.write(bloc)
    empreinte = h.hexdigest()
    if attendu and empreinte != attendu:
        temporaire.unlink(missing_ok=True)
        sys.exit(f"SHA-1 incorrect pour {entree['titre']} : {empreinte} au lieu de {attendu}")
    os.replace(temporaire, cible)
    return {**entree, "sha1": empreinte, "taille": taille}, True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--construire", action="store_true", help="reconstruire ensuite la base DuckDB")
    parser.add_argument("--annees", nargs="*", type=int, help="limiter aux années indiquées")
    args = parser.parse_args()

    reponse = requests.get(f"{API}/datasets/{DATASET_ID}/", timeout=15, headers=ENTETES)
    reponse.raise_for_status()
    jeu = reponse.json()
    print(f"Jeu de données : {jeu['title'].strip()}")

    choix = choisir_ressources(jeu["resources"])
    annees = sorted({a for a, _ in choix})
    if args.annees:
        annees = [a for a in annees if a in args.annees]
    incompletes = [a for a in annees if any((a, r) not in choix for r in RUBRIQUES)]
    if incompletes:
        print(f"  Années incomplètes, ignorées : {incompletes}")
        annees = [a for a in annees if a not in incompletes]

    anciennes = {}
    if MANIFESTE.exists():
        anciennes = {(e["annee"], e["rubrique"]): e for e in json.loads(MANIFESTE.read_text(encoding="utf-8"))}

    manifeste = dict(anciennes)
    for annee in annees:
        for rubrique in RUBRIQUES:
            cible = BRUT_DIR / str(annee) / f"{rubrique}.csv"
            entree, nouveau = telecharger(choix[(annee, rubrique)], cible, anciennes.get((annee, rubrique)))
            manifeste[(annee, rubrique)] = {"annee": annee, "rubrique": rubrique, **entree}
            etat = "téléchargé" if nouveau else "déjà à jour"
            verif = "SHA-1 vérifié" if entree["sha1_publie"] else "pas de SHA-1 publié"
            print(f"  {annee} {rubrique:<17} {entree['taille'] / 1e6:6.1f} Mo  {etat}, {verif}")

    BRUT_DIR.mkdir(parents=True, exist_ok=True)
    temporaire = MANIFESTE.with_name(MANIFESTE.name + ".part")
    temporaire.write_text(json.dumps(sorted(manifeste.values(), key=lambda e: (e["annee"], e["rubrique"])),
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporaire, MANIFESTE)

    if args.construire:
        # Arguments maîtrisés, pas de shell
        subprocess.run([sys.executable, str(DATA_DIR / "create_duckdb.py")], check=True)  # noqa: S603


if __name__ == "__main__":
    main()
