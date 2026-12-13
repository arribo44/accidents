#!/usr/bin/env python3
"""
Construit la base DuckDB à partir des fichiers BAAC téléchargés par telecharger.py,
en harmonisant les formats successifs (2005-2018, puis 2019 et suivantes).

Harmonisation :
- encodage : les fichiers anciens en Windows-1252 sont convertis en UTF-8 ;
- séparateur (virgule, tabulation, point-virgule) détecté pour chaque fichier ;
- identifiant : « Accident_Id » (2022) renommé en num_acc ;
- département : code sur 3 caractères avant 2019 (« 590 » -> « 59 », « 201 » -> « 2A ») ;
- commune : code INSEE complet reconstitué avant 2019 (département + numéro) ;
- coordonnées : entiers en 1/100 000 de degré avant 2019, décimales à virgule ensuite ;
  hors de l'emprise du département, elles sont ignorées (NULL) ;
- heure : « 1730 » ou « 17:30 » ; codes « -1 » (non renseigné) -> NULL ;
- lieux : depuis 2023, plusieurs lignes par accident : la première est reprise dans
  la table accidents, toutes restent dans la table lieux.

Tables : accidents, lieux, vehicules, usagers, departements, communes, nomenclatures,
modes, fichiers_sources, metadonnees ; vues avec libellés accidents_libelles,
usagers_libelles, vehicules_libelles.

La base est construite dans un fichier temporaire puis substituée d'un coup
(os.replace) : le site ne lit jamais une base à moitié construite. Les fichiers
complets proposés au téléchargement (Parquet et CSV) sont produits dans DATAS/EXPORTS.

Usage :
    python DATAS/create_duckdb.py
"""

import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb
from nomenclatures import COLLECTIVITES, MODE_PIETON, MODES, NOMENCLATURES, REGION_COLLECTIVITES, TRANCHES_AGE

DATA_DIR = Path(__file__).resolve().parent
BRUT_DIR = DATA_DIR / "BRUT"
MANIFESTE = BRUT_DIR / "sources.json"
DEPARTEMENTS_FILE = DATA_DIR / "v_departement_2026.csv"
REGIONS_FILE = DATA_DIR / "v_region_2026.csv"
COMMUNES_FILE = DATA_DIR / "v_commune_2025.csv"
DUCKDB_DIR = DATA_DIR / "DUCKDB"
DUCKDB_FILE = DUCKDB_DIR / "accidents.duckdb"
EXPORTS_DIR = DATA_DIR / "EXPORTS"
RUBRIQUES = ("caracteristiques", "lieux", "vehicules", "usagers")
RENOMMAGES = {"accident_id": "num_acc", "long": "lon"}

# Emprise (lat min, lat max, lon min, lon max) de chaque territoire : une coordonnée
# hors de l'emprise est une erreur de saisie et n'est pas reprise.
EMPRISES = {
    "metropole": (41.2, 51.2, -5.3, 9.7),
    "971": (15.8, 16.6, -61.9, -60.9), "972": (14.3, 14.95, -61.3, -60.75), "973": (2.0, 6.0, -54.7, -51.5),
    "974": (-21.5, -20.8, 55.1, 55.9), "975": (46.7, 47.2, -56.5, -56.0), "976": (-13.1, -12.6, 44.9, 45.35),
    "977": (17.85, 17.98, -62.95, -62.78), "978": (18.0, 18.13, -63.16, -62.96),
    "986": (-14.4, -13.1, -178.3, -176.0), "987": (-28.0, -7.0, -155.0, -134.0), "988": (-23.0, -19.5, 163.0, 169.0),
}


def litteral(texte):
    return "'" + str(texte).replace("'", "''") + "'"


def cas(colonne, variable):
    """Expression CASE donnant le libellé d'un code"""
    branches = " ".join(f"WHEN {code} THEN {litteral(lib)}" for code, lib in NOMENCLATURES[variable].items())
    return f"CASE {colonne} {branches} END"


def vers_utf8(source, cible):
    """Copie le fichier en UTF-8 (les fichiers anciens sont en Windows-1252)"""
    octets = source.read_bytes()
    try:
        texte = octets.decode("utf-8-sig")
        encodage = "utf-8"
    except UnicodeDecodeError:
        texte = octets.decode("cp1252", errors="replace")
        encodage = "cp1252"
    cible.write_text(texte, encoding="utf-8")
    return encodage


def charger_brut(conn, rubrique, fichiers):
    """Table brut_<rubrique> : toutes les années, colonnes en texte, noms harmonisés"""
    selections = []
    for annee, chemin in fichiers:
        source = f"read_csv({litteral(chemin)}, all_varchar = true, header = true)"
        colonnes = [r[0] for r in conn.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()]
        alias = []
        for c in colonnes:
            nom = RENOMMAGES.get(c.strip().lower(), c.strip().lower())
            alias.append(f'trim("{c}") AS "{nom}"')
        selections.append(f"SELECT {annee} AS annee, row_number() OVER () AS ligne, {', '.join(alias)} FROM {source}")
    conn.execute(f"CREATE TEMP TABLE brut_{rubrique} AS " + " UNION ALL BY NAME ".join(selections))
    n = conn.execute(f"SELECT count(*) FROM brut_{rubrique}").fetchone()[0]
    print(f"  {rubrique:<17} {n:>10,} lignes".replace(",", " "))


def construire(conn, manifeste, dossier_utf8):
    for chemin in (DEPARTEMENTS_FILE, REGIONS_FILE, COMMUNES_FILE):
        if "'" in str(chemin):
            sys.exit(f"Chemin refusé (apostrophe) : {chemin}")

    print("Conversion en UTF-8 et lecture des fichiers bruts...")
    encodages = {}
    par_rubrique = {r: [] for r in RUBRIQUES}
    for e in manifeste:
        source = DATA_DIR / e["fichier"]
        if not source.is_file():
            sys.exit(f"Fichier absent : {source} (relancer DATAS/telecharger.py)")
        cible = dossier_utf8 / f"{e['annee']}_{e['rubrique']}.csv"
        encodages[(e["annee"], e["rubrique"])] = vers_utf8(source, cible)
        par_rubrique[e["rubrique"]].append((e["annee"], cible))
    for rubrique, fichiers in par_rubrique.items():
        charger_brut(conn, rubrique, sorted(fichiers))

    conn.execute("CREATE MACRO code(x) AS TRY_CAST(nullif(nullif(trim(x), ''), '-1') AS SMALLINT)")
    conn.execute("CREATE MACRO decimal_fr(x) AS TRY_CAST(replace(trim(x), ',', '.') AS DOUBLE)")

    print("Référentiels (nomenclatures, modes, départements, communes)...")
    conn.execute("CREATE TABLE nomenclatures (variable VARCHAR, code SMALLINT, libelle VARCHAR, PRIMARY KEY (variable, code))")
    conn.executemany("INSERT INTO nomenclatures VALUES (?, ?, ?)",
                     [(v, c, lib) for v, codes in NOMENCLATURES.items() for c, lib in codes.items()])
    conn.execute("CREATE TABLE modes (catv SMALLINT PRIMARY KEY, mode VARCHAR)")
    conn.executemany("INSERT INTO modes VALUES (?, ?)", [(c, m) for m, codes in MODES.items() for c in codes])

    conn.execute(f"""
        CREATE TABLE departements AS
        SELECT d.DEP AS dep, nfc_normalize(d.LIBELLE) AS nom_dep, d.REG AS region, nfc_normalize(r.LIBELLE) AS nom_region
        FROM read_csv({litteral(DEPARTEMENTS_FILE)}, all_varchar = true) d
        LEFT JOIN read_csv({litteral(REGIONS_FILE)}, all_varchar = true) r USING (REG)
    """)
    conn.executemany("INSERT INTO departements VALUES (?, ?, ?, ?)",
                     [(dep, nom, *REGION_COLLECTIVITES) for dep, nom in COLLECTIVITES.items()])
    conn.execute(f"""
        CREATE TABLE communes AS
        SELECT COM AS com, any_value(nfc_normalize(LIBELLE)) AS nom_commune
        FROM read_csv({litteral(COMMUNES_FILE)}, all_varchar = true)
        WHERE TYPECOM IN ('COM', 'ARM') GROUP BY COM
    """)

    print("Table lieux...")
    conn.execute("""
        CREATE TABLE lieux AS
        SELECT num_acc, annee,
               row_number() OVER (PARTITION BY num_acc ORDER BY ligne) AS rang,
               code(catr) AS catr, nullif(nullif(voie, ''), 'N/A') AS voie, code(circ) AS circ,
               TRY_CAST(nullif(nbv, '-1') AS SMALLINT) AS nbv, code(vosp) AS vosp, code(prof) AS prof,
               code(plan) AS plan, decimal_fr(lartpc) AS lartpc, decimal_fr(larrout) AS larrout,
               code(surf) AS surf, code(infra) AS infra, code(situ) AS situ,
               CASE WHEN TRY_CAST(vma AS SMALLINT) BETWEEN 1 AND 130 THEN TRY_CAST(vma AS SMALLINT) END AS vma,
               nullif(nullif(pr, ''), '(1)') AS pr, nullif(nullif(pr1, ''), '(1)') AS pr1
        FROM brut_lieux
        ORDER BY annee, num_acc, rang
    """)

    print("Table vehicules...")
    conn.execute("""
        CREATE TABLE vehicules AS
        SELECT v.num_acc, v.annee, replace(v.id_vehicule, ' ', '') AS id_vehicule, v.num_veh,
               code(v.senc) AS senc, code(v.catv) AS catv, coalesce(m.mode, 'Autre') AS mode,
               code(v.obs) AS obs, code(v.obsm) AS obsm, code(v.choc) AS choc, code(v.manv) AS manv,
               code(v.motor) AS motor, TRY_CAST(v.occutc AS SMALLINT) AS occutc
        FROM brut_vehicules v
        LEFT JOIN modes m ON m.catv = code(v.catv)
        ORDER BY v.annee, v.num_acc, v.num_veh
    """)

    print("Table usagers...")
    tranches = " ".join(f"WHEN u.annee - u.an_nais BETWEEN {a} AND {b} THEN {litteral(lib)}" for a, b, lib in TRANCHES_AGE)
    conn.execute(f"""
        CREATE TABLE usagers AS
        WITH u AS (
            SELECT num_acc, annee, ligne, replace(id_usager, ' ', '') AS id_usager,
                   replace(id_vehicule, ' ', '') AS id_vehicule, num_veh,
                   code(place) AS place, code(catu) AS catu, code(grav) AS grav, code(sexe) AS sexe,
                   code(an_nais) AS an_nais, code(trajet) AS trajet,
                   code(secu) AS secu, code(secu1) AS secu1, code(secu2) AS secu2, code(secu3) AS secu3,
                   code(locp) AS locp, nullif(nullif(actp, '-1'), '') AS actp, code(etatp) AS etatp
            FROM brut_usagers
        ),
        veh AS (SELECT num_acc, num_veh, any_value(catv) AS catv, any_value(mode) AS mode
                FROM vehicules GROUP BY ALL)
        SELECT u.* EXCLUDE (ligne),
               CASE WHEN u.annee - u.an_nais BETWEEN 0 AND 110 THEN u.annee - u.an_nais END AS age,
               CASE WHEN u.annee - u.an_nais > 110 THEN NULL {tranches} END AS tranche_age,
               veh.catv,
               CASE WHEN u.catu IN (3, 4) THEN {litteral(MODE_PIETON)} ELSE coalesce(veh.mode, 'Autre') END AS mode
        FROM u
        LEFT JOIN veh ON veh.num_acc = u.num_acc AND veh.num_veh = u.num_veh
        ORDER BY u.annee, u.num_acc, u.ligne
    """)

    print("Table accidents...")
    emprises = ", ".join(f"({litteral(t)}, {a}, {b}, {c}, {d})" for t, (a, b, c, d) in EMPRISES.items())
    conn.execute(f"""
        CREATE TABLE accidents AS
        WITH c AS (
            SELECT *,
                CASE
                    WHEN annee >= 2019 THEN
                        CASE WHEN regexp_full_match(dep, '[0-9]') THEN lpad(dep, 2, '0') ELSE upper(dep) END
                    WHEN dep = '201' THEN '2A'
                    WHEN dep = '202' THEN '2B'
                    WHEN dep LIKE '97%' THEN dep
                    ELSE left(lpad(dep, 3, '0'), 2)
                END AS dep_norm
            FROM brut_caracteristiques
        ),
        c2 AS (
            SELECT *,
                CASE
                    WHEN annee >= 2019 THEN
                        CASE WHEN regexp_full_match(com, '[0-9]{{4}}') THEN lpad(com, 5, '0')
                             WHEN com IN ('', 'N/A', '-1') THEN NULL ELSE upper(com) END
                    WHEN TRY_CAST(com AS INTEGER) IS NULL OR TRY_CAST(com AS INTEGER) = 0 THEN NULL
                    WHEN length(dep_norm) = 3 THEN
                        CASE WHEN left(lpad(com, 3, '0'), 1) = right(dep_norm, 1) THEN '97' || lpad(com, 3, '0')
                             ELSE dep_norm || right(lpad(com, 3, '0'), 2) END
                    ELSE dep_norm || lpad(com, 3, '0')
                END AS com_norm,
                CASE WHEN annee >= 2019 THEN decimal_fr(lat) ELSE TRY_CAST(lat AS DOUBLE) / 100000 END AS lat_brut,
                CASE WHEN annee >= 2019 THEN decimal_fr(lon)
                     -- Avant 2019, la longitude ouest des Antilles et de la Guyane est publiée sans signe
                     WHEN dep_norm IN ('971', '972', '973') THEN -abs(TRY_CAST(lon AS DOUBLE) / 100000)
                     ELSE TRY_CAST(lon AS DOUBLE) / 100000 END AS lon_brut,
                CASE WHEN annee >= 2019 THEN TRY_CAST(split_part(hrmn, ':', 1) AS SMALLINT)
                     ELSE TRY_CAST(left(lpad(hrmn, 4, '0'), 2) AS SMALLINT) END AS heure_brut,
                CASE WHEN annee >= 2019 THEN TRY_CAST(split_part(hrmn, ':', 2) AS SMALLINT)
                     ELSE TRY_CAST(right(lpad(hrmn, 4, '0'), 2) AS SMALLINT) END AS minute_brut
            FROM c
        ),
        emprises(territoire, lat_min, lat_max, lon_min, lon_max) AS (VALUES {emprises}),
        bilan AS (
            SELECT num_acc,
                   count(*) AS nb_usagers,
                   count(*) FILTER (WHERE grav = 2) AS nb_tues,
                   count(*) FILTER (WHERE grav = 3) AS nb_blesses_hosp,
                   count(*) FILTER (WHERE grav = 4) AS nb_blesses_legers,
                   count(*) FILTER (WHERE grav = 1) AS nb_indemnes,
                   count(*) FILTER (WHERE catu IN (3, 4)) AS nb_pietons
            FROM usagers GROUP BY num_acc
        ),
        nb_veh AS (SELECT num_acc, count(*) AS nb_vehicules FROM vehicules GROUP BY num_acc)
        SELECT
            c2.num_acc, c2.annee::SMALLINT AS annee, code(c2.mois) AS mois, code(c2.jour) AS jour,
            TRY(make_date(c2.annee::BIGINT, code(c2.mois)::BIGINT, code(c2.jour)::BIGINT)) AS date,
            isodow(TRY(make_date(c2.annee::BIGINT, code(c2.mois)::BIGINT, code(c2.jour)::BIGINT)))::SMALLINT
                AS jour_semaine,
            CASE WHEN heure_brut BETWEEN 0 AND 23 THEN heure_brut END AS heure,
            CASE WHEN minute_brut BETWEEN 0 AND 59 THEN minute_brut END AS minute,
            c2.dep_norm AS dep, d.nom_dep, d.region, d.nom_region,
            c2.com_norm AS com, co.nom_commune,
            nullif(nullif(c2.adr, ''), 'N/A') AS adr,
            CASE WHEN c2.lat_brut BETWEEN e.lat_min AND e.lat_max AND c2.lon_brut BETWEEN e.lon_min AND e.lon_max
                 THEN round(c2.lat_brut, 6) END AS lat,
            CASE WHEN c2.lat_brut BETWEEN e.lat_min AND e.lat_max AND c2.lon_brut BETWEEN e.lon_min AND e.lon_max
                 THEN round(c2.lon_brut, 6) END AS lon,
            code(c2.lum) AS lum, code(c2.agg) AS agg, code(c2."int") AS "int", code(c2.atm) AS atm, code(c2.col) AS col,
            l.catr, l.circ, l.nbv, l.vosp, l.prof, l.plan, l.surf, l.infra, l.situ, l.vma,
            coalesce(nb_veh.nb_vehicules, 0) AS nb_vehicules,
            coalesce(b.nb_usagers, 0) AS nb_usagers, coalesce(b.nb_tues, 0) AS nb_tues,
            coalesce(b.nb_blesses_hosp, 0) AS nb_blesses_hosp, coalesce(b.nb_blesses_legers, 0) AS nb_blesses_legers,
            coalesce(b.nb_indemnes, 0) AS nb_indemnes, coalesce(b.nb_pietons, 0) AS nb_pietons,
            (CASE WHEN b.nb_tues > 0 THEN 1 WHEN b.nb_blesses_hosp > 0 THEN 2 ELSE 3 END)::SMALLINT AS gravite
        FROM c2
        LEFT JOIN departements d ON d.dep = c2.dep_norm
        LEFT JOIN communes co ON co.com = c2.com_norm
        LEFT JOIN emprises e ON e.territoire = CASE WHEN length(c2.dep_norm) = 3 THEN c2.dep_norm ELSE 'metropole' END
        LEFT JOIN lieux l ON l.num_acc = c2.num_acc AND l.rang = 1
        LEFT JOIN bilan b ON b.num_acc = c2.num_acc
        LEFT JOIN nb_veh ON nb_veh.num_acc = c2.num_acc
        ORDER BY annee, dep, date, num_acc
    """)
    # Pas d'index : moteur colonnaire, le tri rend efficaces les filtres année/département.

    print("Vues avec libellés...")
    libelles_acc = ", ".join(f"{cas(f'a.\"{v}\"', v)} AS {v}_libelle"
                             for v in ("lum", "agg", "int", "atm", "col", "catr", "circ", "vosp", "prof",
                                       "plan", "surf", "infra", "situ", "gravite", "jour_semaine"))
    conn.execute(f"CREATE VIEW accidents_libelles AS SELECT a.*, {libelles_acc} FROM accidents a")
    libelles_veh = ", ".join(f"{cas(f'v.{v}', v)} AS {v}_libelle" for v in ("catv", "obs", "obsm", "choc", "manv", "motor"))
    conn.execute(f"""CREATE VIEW vehicules_libelles AS
                     SELECT a.dep, a.nom_dep, a.date, v.*, {libelles_veh}
                     FROM vehicules v JOIN accidents a USING (num_acc, annee)""")
    libelles_usa = ", ".join(f"{cas(f'u.{v}', v)} AS {v}_libelle" for v in ("catu", "grav", "sexe", "trajet", "locp", "etatp"))
    libelles_usa += ", " + ", ".join(f"{cas(f'u.{s}', 'secu')} AS {s}_libelle" for s in ("secu1", "secu2", "secu3"))
    conn.execute(f"""CREATE VIEW usagers_libelles AS
                     SELECT a.dep, a.nom_dep, a.date, u.*, {libelles_usa}, {cas('u.catv', 'catv')} AS catv_libelle
                     FROM usagers u JOIN accidents a USING (num_acc, annee)""")

    print("Provenance et métadonnées...")
    conn.execute("""CREATE TABLE fichiers_sources (annee SMALLINT, rubrique VARCHAR, resource_id VARCHAR, titre VARCHAR,
                    url VARCHAR, last_modified VARCHAR, sha1_publie VARCHAR, sha1 VARCHAR, taille BIGINT,
                    encodage VARCHAR, PRIMARY KEY (annee, rubrique))""")
    conn.executemany("INSERT INTO fichiers_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (e["annee"], e["rubrique"], e["resource_id"], e["titre"], e["url"], e["last_modified"],
         e["sha1_publie"], e["sha1"], e["taille"], encodages[(e["annee"], e["rubrique"])]) for e in manifeste])
    annees = conn.execute("SELECT min(annee), max(annee) FROM accidents").fetchone()
    meta = {
        "date_construction": datetime.now(UTC).isoformat(timespec="seconds"),
        "annee_min": str(annees[0]), "annee_max": str(annees[1]),
        "nb_fichiers": str(len(manifeste)),
    }
    for table in ("accidents", "lieux", "vehicules", "usagers"):
        meta[f"lignes_{table}"] = str(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    conn.execute("CREATE TABLE metadonnees (cle VARCHAR PRIMARY KEY, valeur VARCHAR)")
    conn.executemany("INSERT INTO metadonnees VALUES (?, ?)", list(meta.items()))

    print("\nVérification des données...")
    for ligne in conn.execute("""
        SELECT annee, count(*) AS accidents, sum(nb_tues) AS tues, count(lat) AS geolocalises,
               count(*) FILTER (WHERE nom_dep IS NULL) AS dep_inconnu, count(*) FILTER (WHERE nb_usagers = 0) AS sans_usager
        FROM accidents GROUP BY annee ORDER BY annee
    """).fetchall():
        print(f"  {ligne[0]} : {ligne[1]:>6} accidents, {ligne[2]:>5} tués, {ligne[3] / ligne[1]:>5.1%} géolocalisés, {ligne[4]} dép. inconnu, {ligne[5]} sans usager")
    orphelins = conn.execute("SELECT count(*) FROM usagers u ANTI JOIN accidents a USING (num_acc)").fetchone()[0]
    print(f"  Usagers sans accident : {orphelins}")
    conn.execute("CHECKPOINT")
    return meta


def exporter(base, dossier):
    """Fichiers complets proposés au téléchargement (Parquet et CSV compressé)"""
    print("\nExport des fichiers complets...")
    conn = duckdb.connect(str(base), read_only=True)
    for nom in ("accidents_libelles", "lieux", "vehicules_libelles", "usagers_libelles", "nomenclatures"):
        fichier = nom.replace("_libelles", "")
        conn.execute(f"COPY (SELECT * FROM {nom}) TO {litteral(dossier / f'{fichier}.parquet')} "
                     "(FORMAT parquet, COMPRESSION zstd)")
        conn.execute(f"COPY (SELECT * FROM {nom}) TO {litteral(dossier / f'{fichier}.csv.gz')} "
                     "(FORMAT csv, HEADER, COMPRESSION gzip)")
        print(f"  {fichier} : {(dossier / f'{fichier}.parquet').stat().st_size / 1e6:.1f} Mo (Parquet), "
              f"{(dossier / f'{fichier}.csv.gz').stat().st_size / 1e6:.1f} Mo (CSV)")
    conn.close()


def main():
    if not MANIFESTE.exists():
        sys.exit("Aucune donnée téléchargée : lancer d'abord DATAS/telecharger.py")
    manifeste = json.loads(MANIFESTE.read_text(encoding="utf-8"))

    DUCKDB_DIR.mkdir(parents=True, exist_ok=True)
    temporaire = DUCKDB_FILE.with_name(DUCKDB_FILE.name + ".tmp")
    for f in (temporaire, temporaire.with_name(temporaire.name + ".wal")):
        f.unlink(missing_ok=True)
    exports_tmp = EXPORTS_DIR.with_name(EXPORTS_DIR.name + ".tmp")
    shutil.rmtree(exports_tmp, ignore_errors=True)
    exports_tmp.mkdir()

    print(f"Sources : {len(manifeste)} fichiers")
    try:
        with tempfile.TemporaryDirectory(dir=DUCKDB_DIR) as dossier_utf8:
            conn = duckdb.connect(str(temporaire), config={"preserve_insertion_order": True})
            meta = construire(conn, manifeste, Path(dossier_utf8))
            conn.close()
        exporter(temporaire, exports_tmp)
    except BaseException:
        temporaire.unlink(missing_ok=True)
        shutil.rmtree(exports_tmp, ignore_errors=True)
        raise
    os.chmod(temporaire, 0o644)
    os.replace(temporaire, DUCKDB_FILE)  # substitution atomique
    ancien = EXPORTS_DIR.with_name(EXPORTS_DIR.name + ".ancien")
    shutil.rmtree(ancien, ignore_errors=True)
    if EXPORTS_DIR.exists():
        os.replace(EXPORTS_DIR, ancien)
    os.replace(exports_tmp, EXPORTS_DIR)
    shutil.rmtree(ancien, ignore_errors=True)
    print(f"\n✅ Base DuckDB créée : {DUCKDB_FILE} ({meta['lignes_accidents']} accidents, "
          f"{meta['annee_min']}-{meta['annee_max']})")


if __name__ == "__main__":
    main()
