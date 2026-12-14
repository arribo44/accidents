"""Vues : tableau de bord, victimes, liste et fiche des accidents, téléchargements, API, erreurs"""

import csv
import functools
import io
import logging
import re
import threading

import pandas as pd
import shapely
from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET

from donnees import datagouv, fraicheur, graphiques, requetes, tuiles
from donnees.base import BaseIntrouvable, DelaiDepasse
from donnees.filtres import CRITERES, MESURE_DEFAUT, MESURES, lire_filtres, resume

from .templatetags.format_fr import nombre

logger = logging.getLogger(__name__)
_exports = threading.BoundedSemaphore(settings.EXPORTS_SIMULTANES)
NB_DEPS_GRAPHIQUE = 30
TAILLE_PAGE = 50
POINTS_MAX = 5000
GRAVITES = [("tues", "Tués"), ("blesses_hosp", "Blessés hospitalisés"), ("blesses_legers", "Blessés légers")]
MESURES_VICTIMES = {
    "tues": "Personnes tuées",
    "blesses_hosp": "Blessés hospitalisés",
    "victimes": "Victimes (tués et blessés)",
    "usagers": "Usagers impliqués (y compris indemnes)",
}
# Numéro d'accident : 12 chiffres (année sur 4 chiffres puis numéro d'ordre)
MOTIF_NUM_ACC = re.compile(r"^20[0-9]{10}$")


def gere_erreurs_donnees(vue):
    """Base absente ou requête trop longue : page (ou JSON) explicite, code 503"""
    @functools.wraps(vue)
    def enveloppe(request, *args, **kwargs):
        try:
            return vue(request, *args, **kwargs)
        except BaseIntrouvable:
            cause, delai = "base", 300
            message = "Les données sont en cours de préparation ou de mise à jour."
            logger.error("Base DuckDB introuvable : %s", settings.DUCKDB_FILE)
        except DelaiDepasse:
            cause, delai = "delai", 30
            message = "La requête a pris trop de temps."
            logger.warning("Délai dépassé sur %s", request.path)
        if request.path.startswith("/api/"):
            reponse = JsonResponse({"error": message}, status=503)
        else:
            reponse = page_indisponible(request, cause)
        reponse["Retry-After"] = str(delai)
        return reponse
    return enveloppe


# ---------------------------------------------------------------------------
# Contexte commun : filtres de la barre latérale
# ---------------------------------------------------------------------------

def contexte_filtres(request):
    opts = requetes.options()
    f = lire_filtres(request.GET, opts)
    criteres = []
    for parametre, (variable, titre) in CRITERES.items():
        choisis = f.codes(parametre)
        criteres.append({"parametre": parametre, "titre": titre, "actif": bool(choisis), "modalites": [
            {"code": code, "libelle": lib, "coche": code in choisis}
            for code, lib in opts["nomenclatures"][variable].items()]})
    deps_dispo = [d for d in opts["deps"] if not f.regions or d["region"] in f.regions]
    return opts, f, {
        "f": f,
        "opts": opts,
        "criteres": criteres,
        "deps_dispo": deps_dispo,
        "resume_filtres": resume(f, opts),
        "query_filtres": f.query_string(),
    }


def libeller(df, colonne, variable, opts, cible=None):
    """Ajoute la colonne de libellés (et son rang, pour garder l'ordre des codes)"""
    cible = cible or f"{colonne}_libelle"
    df[cible] = [requetes.libelle(opts, variable, c) for c in df[colonne]]
    df[f"{cible}_rang"] = df[colonne].fillna(99).astype(int)
    return df


def ordre_libelles(opts, variable):
    return list(opts["nomenclatures"][variable].values()) + ["Non renseigné"]


def par_gravite(df, index, ordre=GRAVITES):
    """Format long (index, gravite, nombre) pour les graphiques empilés"""
    long = df.melt(id_vars=index, value_vars=[c for c, _ in ordre], var_name="code", value_name="nombre")
    rangs = {c: i for i, (c, _) in enumerate(ordre)}
    long["gravite"] = long["code"].map(dict(ordre))
    long["gravite_rang"] = long["code"].map(rangs)
    return long


def variation(nouveau, ancien):
    return None if not ancien else nouveau / ancien - 1


# ---------------------------------------------------------------------------
# Tableau de bord
# ---------------------------------------------------------------------------

@require_GET
@gere_erreurs_donnees
def national(request):
    opts, f, ctx = contexte_filtres(request)
    mesure = request.GET.get("carte") if request.GET.get("carte") in MESURES else MESURE_DEFAUT
    ctx.update(page="national", mesure=mesure, mesures=MESURES)
    if not f.complet:
        return render(request, "tableau/national.html", ctx)

    agg = requetes.agregats(f)
    if agg.empty:
        ctx["vide"] = True
        return render(request, "tableau/national.html", ctx)
    colonnes_somme = ["accidents", "accidents_mortels", "tues", "blesses_hosp", "blesses_legers", "victimes"]
    annuel = requetes.ajouter_mesures(agg.groupby("annee", as_index=False)[colonnes_somme].sum())
    for c in ("accidents", "tues", "blesses_hosp", "indice"):
        annuel[f"variation_{c}"] = annuel[c].pct_change()
    totaux = annuel[colonnes_somme].sum()
    premiere, derniere = annuel.iloc[0], annuel.iloc[-1]

    titre_mesure, colonne = MESURES[mesure]
    par_dep = requetes.ajouter_mesures(agg.groupby("dep").agg(
        nom_dep=("nom_dep", "first"), nom_region=("nom_region", "first"),
        **{c: (c, "sum") for c in colonnes_somme}))
    par_dep["libelle"] = par_dep.index + " - " + par_dep["nom_dep"]
    format_mesure = ",.1f" if mesure == "indice" else ",.0f"
    deps_tries = par_dep.sort_values(colonne, ascending=False)
    deps_graphique = deps_tries.head(NB_DEPS_GRAPHIQUE).reset_index()
    outre_mer = par_dep[par_dep.index.str.len() == 3].reset_index()

    victimes_annee = par_gravite(annuel, "annee")
    mois = libeller(requetes.repartition(f, "mois"), "mois", "mois", opts)
    heures = requetes.heure_jour(f)
    heures = libeller(heures, "jour_semaine", "jour_semaine", opts, cible="jour")
    lum = libeller(requetes.repartition(f, "lum"), "lum", "lum", opts)
    atm = libeller(requetes.repartition(f, "atm"), "atm", "atm", opts)
    col = libeller(requetes.repartition(f, "col"), "col", "col", opts)
    catr = requetes.ajouter_mesures(libeller(requetes.repartition(f, "catr"), "catr", "catr", opts))
    milieu = libeller(requetes.repartition(f, "agg"), "agg", "agg", opts)
    milieu = milieu.rename(columns={"agg_libelle": "milieu", "agg_libelle_rang": "milieu_rang"})
    milieu = milieu[milieu["agg"].notna()]

    territoires = cartes_territoires(f, par_dep, colonne, titre_mesure, format_mesure)
    territoire = choisir_territoire(request, territoires)

    ctx.update(
        territoires=territoires,
        territoire=territoire,
        totaux=totaux,
        indice=100 * totaux["tues"] / totaux["accidents"] if totaux["accidents"] else None,
        premiere_annee=int(premiere["annee"]), derniere_annee=int(derniere["annee"]),
        evolution_accidents=variation(derniere["accidents"], premiere["accidents"]) if len(annuel) > 1 else None,
        evolution_tues=variation(derniere["tues"], premiere["tues"]) if len(annuel) > 1 else None,
        annuel=annuel.to_dict("records"),
        outre_mer=outre_mer.sort_values("dep").to_dict("records"),
        deps_tronques=len(par_dep) > NB_DEPS_GRAPHIQUE,
        titre_mesure=titre_mesure,
        catr_table=catr.to_dict("records"),
        notes=notes_methodologiques(f, annuel),
        graphiques={
            "spark_accidents": graphiques.mini_courbe(annuel.set_index("annee")["accidents"]),
            "spark_tues": graphiques.mini_courbe(annuel.set_index("annee")["tues"]),
            "spark_hosp": graphiques.mini_courbe(annuel.set_index("annee")["blesses_hosp"]),
            "accidents_annee": graphiques.colonnes(annuel, "annee", "accidents", "Année", "Accidents corporels",
                                                   hauteur=260),
            "tues_annee": graphiques.courbe(annuel, "tues", "Personnes tuées", hauteur=260),
            "victimes_annee": graphiques.colonnes(victimes_annee, "annee", "nombre", "Année", "Victimes",
                                                  couleur="gravite", ordre_couleur=[g for _, g in GRAVITES],
                                                  titre_couleur="Gravité", hauteur=260),
            "mois": graphiques.colonnes(mois, "mois_libelle", "accidents", "Mois", "Accidents",
                                        ordre=ordre_libelles(opts, "mois"), hauteur=240),
            "heures": graphiques.carte_chaleur(heures, "heure", "jour", "accidents", "Heure", "Jour",
                                               "Accidents", ordre_y=ordre_libelles(opts, "jour_semaine")),
            "milieu": graphiques.anneau(milieu, "milieu", "tues", "Milieu", "Tués",
                                        ordre=ordre_libelles(opts, "agg")),
            "lum": graphiques.barres(lum, "accidents", "lum_libelle", "Accidents", hauteur=200),
            "atm": graphiques.barres(atm, "accidents", "atm_libelle", "Accidents", hauteur=260),
            "col": graphiques.barres(col, "tues", "col_libelle", "Personnes tuées", hauteur=220),
            "catr": graphiques.barres(catr, "indice", "catr_libelle", "Tués pour 100 accidents",
                                      format_x=",.1f", hauteur=230),
            "departements": graphiques.barres(deps_graphique, colonne, "libelle", titre_mesure,
                                              format_x=format_mesure, hauteur=max(160, 18 * len(deps_graphique))),
        },
    )
    return render(request, "tableau/national.html", ctx)


def territoires_presents(deps):
    """Territoires cartographiables parmi les départements `deps` : la métropole d'abord, puis l'outre-mer
    dans l'ordre des icônes. Chaque entrée : code, nom, court, icone et, pour l'outre-mer, le cadre."""
    contours = graphiques.contours_outre_mer()
    territoires = []
    if any(len(d) == 2 for d in deps):
        territoires.append({"code": "metropole", "nom": "France métropolitaine", "court": "Métropole",
                            "icone": contours["icones"]["metropole"], "cadre": None, "notes": []})
    for code, t in contours["territoires"].items():
        if code in deps:
            territoires.append({"code": code, "nom": t["nom"], "court": t["court"], "icone": contours["icones"][code],
                                "cadre": t.get("cadre"), "nom_cadre": t.get("nom_cadre"),
                                "hors_cadre": t.get("hors_cadre"), "nom_zoom": t.get("nom_zoom", t.get("nom_cadre")),
                                "hors_zoom": t.get("hors_zoom", t.get("hors_cadre")), "notes": []})
    return territoires


def choisir_territoire(request, territoires):
    """Territoire affiché d'abord : celui de l'adresse (?territoire=…) s'il est disponible, sinon le premier"""
    demande = request.GET.get("territoire")
    codes = [t["code"] for t in territoires]
    return demande if demande in codes else (codes[0] if codes else None)


def pluriel(n, mot):
    return f"{nombre(n)} {mot}{'s' if n > 1 else ''}"


def cartes_territoires(f, par_dep, colonne, titre_mesure, format_mesure):
    """Une carte choroplèthe par territoire présent dans la sélection : la métropole par département,
    puis chaque territoire d'outre-mer par commune."""
    territoires = territoires_presents(set(par_dep.index))
    outre_mer = tuple(t["code"] for t in territoires if t["code"] != "metropole")
    par_com = requetes.ajouter_mesures(requetes.par_commune(f, outre_mer).copy()) if outre_mer else None
    for t in territoires:
        if t["code"] == "metropole":
            t["maille"] = "par département"
            t["spec"] = graphiques.carte_departements(par_dep, colonne, titre_mesure, format_valeur=format_mesure)
            continue
        communes = par_com[par_com["dep"] == t["code"]].set_index("com")
        tous = {c["properties"]["code"] for c in graphiques.contours_territoire(t["code"], None)}
        visibles = {c["properties"]["code"] for c in graphiques.contours_territoire(t["code"], "zoom")}
        hors_cadre = int(communes.loc[communes.index.isin(tous - visibles), "accidents"].sum())
        inconnus = int(communes.loc[~communes.index.isin(tous), "accidents"].sum())
        t["maille"] = (t["nom_zoom"] + ", " if t["nom_zoom"] else "") + "par commune"
        if hors_cadre:
            t["notes"].append(f"{pluriel(hors_cadre, 'accident')} dans les communes hors du cadre de la carte "
                              f"({t['hors_zoom']}) : comptés dans les totaux.")
        if inconnus:
            raison = ("Saint-Barthélemy et Saint-Martin, rattachées à la Guadeloupe jusqu'en 2007, et anciens codes"
                      if t["code"] == "971" else "anciens codes de commune")
            t["notes"].append(f"{pluriel(inconnus, 'accident')} avec un code commune absent du fond de carte "
                              f"({raison}) : comptés dans les totaux, pas sur la carte.")
        t["spec"] = graphiques.carte_communes_outre_mer(t["code"], communes, colonne, titre_mesure,
                                                        format_valeur=format_mesure)
    return territoires


def notes_methodologiques(f, annuel):
    notes = []
    annees = set(annuel["annee"])
    if 2020 in annees:
        notes.append("2020 : la circulation a fortement baissé pendant les confinements (crise sanitaire), "
                     "d'où le creux des accidents et des victimes.")
    if any(a >= 2018 for a in annees) and any(a < 2018 for a in annees):
        notes.append("Depuis 2018, l'indicateur « blessé hospitalisé » n'est plus labellisé par l'Autorité de la "
                     "statistique publique : les comparaisons avant/après sont à faire avec prudence.")
    if any(a < 2019 for a in annees) and any(a >= 2019 for a in annees):
        notes.append("En 2019, le recueil des données a évolué (nouvelles catégories de véhicules, "
                     "équipements de sécurité, vitesse maximale autorisée) : certaines variables ne sont "
                     "pas strictement comparables avant et après.")
    return notes


# ---------------------------------------------------------------------------
# Victimes
# ---------------------------------------------------------------------------

@require_GET
@gere_erreurs_donnees
def victimes(request):
    opts, f, ctx = contexte_filtres(request)
    mesure = request.GET.get("victimes") if request.GET.get("victimes") in MESURES_VICTIMES else "tues"
    ctx.update(page="victimes", mesure=mesure, mesures=MESURES_VICTIMES)
    if not f.complet:
        return render(request, "tableau/victimes.html", ctx)
    titre = MESURES_VICTIMES[mesure]

    modes = requetes.usagers_par(f, ("mode",))
    if modes.empty:
        ctx["vide"] = True
        return render(request, "tableau/victimes.html", ctx)
    totaux = modes[["usagers", "tues", "blesses_hosp", "blesses_legers", "victimes"]].sum()
    modes["part"] = modes[mesure] / modes[mesure].sum() if modes[mesure].sum() else 0
    modes = modes.sort_values(mesure, ascending=False)

    mode_annee = requetes.usagers_par(f, ("annee", "mode"))
    principaux = list(modes["mode"].head(7))
    mode_annee = mode_annee[mode_annee["mode"].isin(principaux)]

    catu = libeller(requetes.usagers_par(f, ("annee", "catu")), "catu", "catu", opts)
    catu["categorie"] = catu["catu_libelle"].replace(
        {opts["nomenclatures"]["catu"].get(4, ""): opts["nomenclatures"]["catu"][3]})
    catu = catu.groupby(["annee", "categorie"], as_index=False)[mesure].sum()

    ages = requetes.usagers_par(f, ("tranche_age", "sexe"))
    ages = ages[ages["tranche_age"].notna() & ages["sexe"].isin([1, 2])].copy()
    ages["sexe"] = ages["sexe"].map(opts["nomenclatures"]["sexe"])
    ages["valeur"] = ages[mesure]

    trajet = libeller(requetes.usagers_par(f, ("trajet",)), "trajet", "trajet", opts)
    trajet = trajet[trajet["trajet"].fillna(0) != 0]
    gravite_modes = par_gravite(modes, "mode")

    ctx.update(
        titre_mesure=titre,
        totaux=totaux,
        modes=modes.to_dict("records"),
        graphiques={
            "modes_annee": graphiques.courbe(mode_annee, mesure, titre, couleur="mode", titre_couleur="Mode",
                                             ordre_couleur=principaux),
            "modes_gravite": graphiques.barres_empilees(gravite_modes, "nombre", "mode", "gravite", "Victimes",
                                                        ordre_couleur=[g for _, g in GRAVITES],
                                                        titre_couleur="Gravité",
                                                        hauteur=max(200, 26 * len(modes))),
            "catu": graphiques.courbe(catu, mesure, titre, couleur="categorie", titre_couleur="Catégorie",
                                      hauteur=260),
            "pyramide": graphiques.pyramide(ages, titre) if not ages.empty else None,
            "trajet": graphiques.barres(trajet, mesure, "trajet_libelle", titre, hauteur=220),
        },
    )
    return render(request, "tableau/victimes.html", ctx)


# ---------------------------------------------------------------------------
# Liste, carte et fiche des accidents
# ---------------------------------------------------------------------------

def lire_entier(get, nom, defaut, minimum=0, maximum=10**8):
    try:
        return max(minimum, min(int(get.get(nom, defaut)), maximum))
    except (TypeError, ValueError):
        return defaut


@require_GET
@gere_erreurs_donnees
def accidents(request):
    opts, f, ctx = contexte_filtres(request)
    tri = request.GET.get("tri") if request.GET.get("tri") in requetes.TRIS_LISTE else "gravite"
    ctx.update(page="accidents", tri=tri)
    if not f.complet:
        return render(request, "tableau/accidents.html", ctx)

    total, geolocalises = requetes.compter_geolocalises(f)
    nb_pages = max(1, -(-total // TAILLE_PAGE))
    numero = lire_entier(request.GET, "page", 1, 1, nb_pages)
    liste = requetes.liste_accidents(f, tri, (numero - 1) * TAILLE_PAGE, TAILLE_PAGE)
    for variable in ("agg", "catr", "lum", "gravite"):
        liste = libeller(liste, variable, variable, opts)

    territoires = cartes_points_territoires(f, opts)
    ctx.update(
        territoires=territoires, territoire=choisir_territoire(request, territoires),
        query_onglets=f"{f.query_string()}&tri={tri}",
        total=total, geolocalises=geolocalises,
        accidents=liste.to_dict("records"), numero=numero, nb_pages=nb_pages,
        precedente=numero - 1 if numero > 1 else None, suivante=numero + 1 if numero < nb_pages else None,
    )
    return render(request, "tableau/accidents.html", ctx)


def cartes_points_territoires(f, opts):
    """Une carte des accidents géolocalisés par territoire présent dans la sélection, sur fond des
    départements (métropole) ou des communes (outre-mer). Les points (les POINTS_MAX plus graves de chaque
    territoire) sont chargés par la carte elle-même depuis /api/points/, à l'ouverture de son onglet :
    la page reste légère quel que soit le nombre de territoires."""
    par_dep = requetes.geolocalises_par_dep(f)
    territoires = territoires_presents(set(par_dep))
    ordre = ordre_libelles(opts, "gravite")
    for t in territoires:
        code = t["code"]
        cadre = tuple(t["cadre"]) if t["cadre"] else None
        nb = requetes.compter_points(f, code, cadre)
        url = f"{reverse('api_points', args=[code])}?{f.query_string()}"
        if code == "metropole":
            t["maille"] = "accidents géolocalisés"
            fond = graphiques.contours_metropole({d for d in par_dep if len(d) == 2})
            t["spec"] = graphiques.carte_points(url, fond, ordre, hauteur=560)
        else:
            t["maille"] = (t["nom_cadre"] + ", " if t["nom_cadre"] else "") + "accidents géolocalisés"
            t["spec"] = graphiques.carte_points(url, graphiques.contours_territoire(code), ordre)
            hors_cadre = par_dep.get(code, 0) - nb if cadre else 0
            if hors_cadre:
                t["notes"].append(f"{pluriel(hors_cadre, 'accident')} géolocalisé{'s' if hors_cadre > 1 else ''} "
                                  f"hors du cadre de la carte ({t['hors_cadre']}) : dans la liste, pas sur la carte.")
        if nb > POINTS_MAX:
            t["notes"].insert(0, f"Les {nombre(POINTS_MAX)} accidents les plus graves sur {nombre(nb)} "
                                 "(les plus récents d'abord) : choisir un département ou moins d'années pour "
                                 "les voir tous.")
    return territoires


@require_GET
@gere_erreurs_donnees
def api_points(request, territoire):
    """Points de la carte des accidents d'un territoire (JSON), pour la sélection de l'adresse"""
    territoires = graphiques.contours_outre_mer()["territoires"]
    if territoire != "metropole" and territoire not in territoires:
        raise Http404("Territoire inconnu")
    opts = requetes.options()
    f = lire_filtres(request.GET, opts)
    if not f.complet:
        return JsonResponse([], safe=False)
    cadre = territoires[territoire].get("cadre") if territoire != "metropole" else None
    pts = requetes.points(f, POINTS_MAX, territoire, tuple(cadre) if cadre else None)
    pts = libeller(pts, "gravite", "gravite", opts)
    pts = pts.assign(date=pts["date"].astype(str), lien="/accidents/" + pts["num_acc"] + "/")
    colonnes = ["lat", "lon", "gravite", "gravite_libelle", "date", "nb_tues", "nb_blesses_hosp",
                "nb_blesses_legers", "nom_commune", "lien"]
    return HttpResponse(pts[colonnes].to_json(orient="records", force_ascii=False),
                        content_type="application/json; charset=utf-8")


@require_GET
def tuile(request, z, x, y):
    """Tuile du fond de carte, relayée depuis le serveur de tuiles et gardée en cache (donnees/tuiles.py)"""
    z, x, y = int(z), int(x), int(y)
    if not tuiles.actif() or not tuiles.autorisee(z, x, y):
        raise Http404("Tuile hors des territoires")
    try:
        contenu = tuiles.tuile(z, x, y)
    except tuiles.TuileIndisponible:
        return HttpResponse(status=502)
    reponse = HttpResponse(contenu, content_type="image/png")
    reponse["Cache-Control"] = "public, max-age=604800"
    return reponse


def fond_accident(acc):
    """Fond de la carte d'un accident : son département (métropole) ou les communes voisines (outre-mer)"""
    dep = acc["dep"]
    if len(dep) == 2:
        return graphiques.contours_metropole({dep})
    if dep not in graphiques.contours_outre_mer()["territoires"]:
        return []
    point = shapely.geometry.Point(acc["lon"], acc["lat"])
    communes = graphiques.contours_territoire(dep, None)
    return [c for c in communes if shapely.geometry.shape(c["geometry"]).distance(point) < 0.15]


def _libelles_ligne(ligne, variables, opts):
    return [{"titre": titre, "valeur": requetes.libelle(opts, v, ligne.get(v))} for v, titre in variables]


@require_GET
@gere_erreurs_donnees
def accident(request, num_acc):
    if not MOTIF_NUM_ACC.match(num_acc):
        raise Http404("Numéro d'accident invalide")
    opts, f, ctx = contexte_filtres(request)
    acc = requetes.accident(num_acc)
    if acc is None:
        raise Http404("Accident inconnu")
    acc = {k: (None if not isinstance(v, str) and pd.isna(v) else v) for k, v in acc.items()}
    conditions = _libelles_ligne(acc, [("lum", "Luminosité"), ("atm", "Conditions atmosphériques"),
                                       ("agg", "Milieu"), ("int", "Intersection"), ("col", "Type de collision")],
                                 opts)
    route = _libelles_ligne(acc, [("catr", "Type de route"), ("circ", "Régime de circulation"),
                                  ("vosp", "Voie réservée"), ("prof", "Profil"), ("plan", "Tracé en plan"),
                                  ("surf", "État de la surface"), ("infra", "Aménagement"),
                                  ("situ", "Situation")], opts)

    vehicules = requetes.vehicules_de(num_acc)
    for v in ("catv", "obs", "obsm", "choc", "manv", "motor"):
        vehicules = libeller(vehicules, v, v, opts)
    usagers = requetes.usagers_de(num_acc)
    for v in ("catu", "grav", "sexe", "trajet"):
        usagers = libeller(usagers, v, v, opts)
    usagers["equipements"] = [
        ", ".join(requetes.libelle(opts, "secu", s) for s in (u.secu1, u.secu2, u.secu3)
                  if s is not None and not pd.isna(s) and s not in (0, 8)) or "–"
        for u in usagers.itertuples()]

    carte = None
    if acc.get("lat") is not None:
        pt = pd.DataFrame([{**{k: acc[k] for k in ("lat", "lon", "gravite", "date", "nb_tues", "nb_blesses_hosp",
                                                   "nb_blesses_legers", "nom_commune")},
                            "gravite_libelle": requetes.libelle(opts, "gravite", acc["gravite"]), "lien": ""}])
        carte = graphiques.carte_points(pt, fond_accident(acc), ordre_libelles(opts, "gravite"), hauteur=360)

    ctx.update(
        page="accidents", acc=acc, conditions=conditions, route=route,
        gravite=requetes.libelle(opts, "gravite", acc["gravite"]),
        jour=requetes.libelle(opts, "jour_semaine", acc["jour_semaine"]),
        lieux=requetes.lieux_de(num_acc).to_dict("records"),
        vehicules=vehicules.to_dict("records"), usagers=usagers.to_dict("records"),
        graphiques={"carte": carte},
    )
    return render(request, "tableau/accident.html", ctx)


# ---------------------------------------------------------------------------
# Téléchargements
# ---------------------------------------------------------------------------

FICHIERS_COMPLETS = {
    "accidents": ("Accidents", "Une ligne par accident : date, heure, lieu (département, commune, coordonnées), "
                  "conditions, route, bilan (tués, blessés), avec les codes et leurs libellés.", "lignes_accidents"),
    "usagers": ("Usagers", "Une ligne par personne impliquée : catégorie, gravité, sexe, âge, motif du "
                "déplacement, équipements de sécurité, véhicule occupé.", "lignes_usagers"),
    "vehicules": ("Véhicules", "Une ligne par véhicule impliqué : catégorie, mode, obstacle heurté, point de choc, "
                  "manœuvre, motorisation.", "lignes_vehicules"),
    "lieux": ("Lieux", "Une ligne par lieu (plusieurs par accident depuis 2023) : type de route, voie, profil, "
              "tracé, surface, aménagement, vitesse maximale autorisée.", "lignes_lieux"),
    "nomenclatures": ("Nomenclatures", "Libellé de chaque code (variable, code, libellé).", None),
}
FORMATS = {"parquet": "Parquet", "csv.gz": "CSV compressé (gzip)"}
TABLES_SELECTION = {
    "accidents": "Accidents", "usagers": "Usagers", "vehicules": "Véhicules", "lieux": "Lieux",
}


def fichiers_complets(meta):
    """Fichiers produits par create_duckdb.py dans EXPORTS_DIR (liste fermée)"""
    resultat = []
    for nom, (titre, description, cle_lignes) in FICHIERS_COMPLETS.items():
        formats = []
        for ext, libelle in FORMATS.items():
            chemin = settings.EXPORTS_DIR / f"{nom}.{ext}"
            if chemin.is_file():
                formats.append({"ext": ext, "libelle": libelle, "taille": chemin.stat().st_size})
        if formats:
            resultat.append({"nom": nom, "titre": titre, "description": description, "formats": formats,
                             "lignes": int(meta[cle_lignes]) if cle_lignes and meta.get(cle_lignes) else None})
    return resultat


def tableau_officiel(jeu, etats):
    """Une ligne par année : les quatre fichiers BAAC utilisés par le site"""
    annuels = datagouv.fichiers_annuels(jeu)
    lignes = []
    for annee in sorted({a for a, _ in annuels}, reverse=True):
        cellules = []
        for rubrique in datagouv.RUBRIQUES:
            r = annuels.get((annee, rubrique))
            cellules.append({"r": r, "rubrique": datagouv.LIBELLES_RUBRIQUES[rubrique],
                             "etat": etats.get((annee, rubrique))})
        lignes.append({"annee": annee, "cellules": cellules})
    return lignes


@require_GET
def telechargements(request):
    ctx = {"page": "telechargements", "url_jeu": datagouv.url_jeu(), "tables_selection": TABLES_SELECTION}
    try:
        opts, f, ctx_filtres = contexte_filtres(request)
        meta = requetes.metadonnees()
        ctx.update(ctx_filtres, meta=meta, fichiers=fichiers_complets(meta))
        if f.complet:
            ctx["nb_selection"] = requetes.compter_accidents(f)
        ctx["opts"] = None  # pas de barre de filtres sur cette page
    except BaseIntrouvable:
        meta = {}
        ctx["base_absente"] = True

    try:
        jeu, perime = datagouv.jeu_de_donnees()
    except datagouv.DataGouvIndisponible:
        jeu, perime = None, False
    ctx.update(jeu=jeu, liste_ancienne=perime, verification_active=settings.DATAGOUV_VERIFIER,
               fraicheur=fraicheur.verifier() if meta else None)
    if jeu:
        etats = fraicheur.etat_fichiers(jeu) if meta else {}
        ctx["officiels"] = tableau_officiel(jeu, etats)
        # Seules les notices des bases annuelles utilisées par le site sont proposées
        ctx["documents"] = sorted((r for r in jeu["ressources"] if r.format == "pdf" and r.documente_bases_annuelles),
                                  key=lambda r: (r.type != "documentation" and r.type != "update", r.titre))
    return render(request, "tableau/telechargements.html", ctx)


@require_GET
def fichier_complet(request, nom, ext):
    """Fichier complet produit par create_duckdb.py (nom et format pris dans une liste fermée)"""
    if nom not in FICHIERS_COMPLETS or ext not in FORMATS:
        raise Http404("Fichier inconnu")
    chemin = settings.EXPORTS_DIR / f"{nom}.{ext}"
    if not chemin.is_file():
        raise Http404("Fichier absent")
    meta = {}
    try:
        meta = requetes.metadonnees()
    except BaseIntrouvable:
        pass
    periode = f"_{meta['annee_min']}-{meta['annee_max']}" if meta.get("annee_min") else ""
    return FileResponse(open(chemin, "rb"), as_attachment=True,  # noqa: SIM115 (fermé par FileResponse)
                        filename=f"baac_{nom}{periode}.{ext}",
                        content_type="application/vnd.apache.parquet" if ext == "parquet" else "application/gzip")


def cellule_sure(v):
    """Neutralise les formules dans les tableurs (injection CSV) ; booléens et nombres inchangés"""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@require_GET
@gere_erreurs_donnees
def export_csv(request, table):
    if table not in TABLES_SELECTION:
        raise Http404("Table inconnue")
    opts, f, ctx = contexte_filtres(request)
    ctx["page"] = "telechargements"
    if not f.complet:
        return render(request, "erreur.html", {**ctx, "titre": "Export impossible",
                      "message": "Sélectionner au moins une année dans les filtres."}, status=400)
    nb = requetes.compter_export(f, table)
    if nb > settings.EXPORT_MAX_LIGNES:
        return render(request, "erreur.html", {
            **ctx, "titre": "Export trop volumineux",
            "message": f"La sélection compte {nombre(nb)} lignes, au-delà de la limite de "
                       f"{nombre(settings.EXPORT_MAX_LIGNES)} lignes. Réduire les années ou les départements, "
                       "ou télécharger le fichier complet."},
            status=413)
    if not _exports.acquire(blocking=False):
        return trop_de_requetes(request, cause="exports", attente=30)

    def lignes():
        try:
            tampon = io.StringIO()
            ecrivain = csv.writer(tampon)
            tampon.write("﻿")  # BOM : accents corrects à l'ouverture dans Excel
            for i, lot in enumerate(requetes.flux_export(f, table)):
                if i == 0:
                    ecrivain.writerow(lot)  # en-têtes
                else:
                    ecrivain.writerows([cellule_sure(v) for v in ligne] for ligne in lot)
                yield tampon.getvalue()
                tampon.seek(0)
                tampon.truncate()
        finally:
            _exports.release()

    reponse = StreamingHttpResponse(lignes(), content_type="text/csv; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="baac_{table}_selection.csv"'
    return reponse


# ---------------------------------------------------------------------------
# API JSON
# ---------------------------------------------------------------------------

@require_GET
@gere_erreurs_donnees
def api_fraicheur(request):
    return JsonResponse(fraicheur.verifier())


# ---------------------------------------------------------------------------
# Thème et pages d'erreur
# ---------------------------------------------------------------------------

@require_GET
def choisir_theme(request):
    """Mémorise le thème choisi (cookie) puis revient à la page d'origine.

    Utilisé sans JavaScript ; avec JavaScript, le cookie est posé dans la page.
    Le thème est pris dans une liste fermée et le retour se fait uniquement
    vers un chemin local (pas de redirection ouverte).
    """
    codes = {code for code, _ in settings.THEMES}
    theme = request.GET.get("t", "")
    suivant = request.GET.get("suivant", "/")
    if not (suivant.startswith("/") and not suivant.startswith("//") and "\\" not in suivant
            and url_has_allowed_host_and_scheme(suivant, allowed_hosts=None)):
        suivant = "/"
    response = HttpResponseRedirect(suivant)
    if theme in codes:
        response.set_cookie(settings.THEME_COOKIE, theme, max_age=365 * 24 * 3600,
                            samesite="Lax", secure=request.is_secure(), httponly=False)
    return response


def _est_api(request):
    return "/api/" in request.path


def requete_invalide(request, exception=None):
    """400 : requête mal formée ou nom d'hôte refusé (ALLOWED_HOSTS) ; rien n'est repris de la requête"""
    if _est_api(request):
        return JsonResponse({"error": "Requête invalide."}, status=400)
    return render(request, "erreurs/400.html", status=400)


def acces_refuse(request, exception=None):
    if _est_api(request):
        return JsonResponse({"error": "Accès refusé."}, status=403)
    return render(request, "erreurs/403.html", {"cause": "acces"}, status=403)


def echec_csrf(request, reason=""):
    """403 : jeton CSRF absent ou expiré (CSRF_FAILURE_VIEW). La raison technique va au journal."""
    logger.warning("Échec CSRF sur %s : %s", request.path[:200], reason)
    if _est_api(request):
        return JsonResponse({"error": "Jeton de sécurité expiré : recharger la page."}, status=403)
    return render(request, "erreurs/403.html", {"cause": "csrf"}, status=403)


def trop_de_requetes(request, cause="debit", attente=60):
    """429 : limite de débit par adresse IP, ou trop d'exports simultanés"""
    if _est_api(request):
        response = JsonResponse({"error": "Trop de requêtes : réessayer dans un instant."}, status=429)
    else:
        response = render(request, "erreurs/429.html", {"cause": cause, "attente": attente}, status=429)
    response["Retry-After"] = str(attente)
    return response


def page_introuvable(request, exception=None):
    return render(request, "erreurs/404.html", {"chemin": request.path[:200]}, status=404)


def erreur_serveur(request):
    """500 : gabarit sans accès aux données (elles peuvent être la cause de l'erreur)"""
    return render(request, "erreurs/500.html", {"chemin": request.path[:200]}, status=500)


def page_indisponible(request, cause="base"):
    """503 : base absente (reconstruction en cours) ou requête trop longue"""
    chemin = request.path if request.path.startswith("/") and not request.path.startswith("//") else "/"
    return render(request, "erreurs/503.html", {"cause": cause, "chemin": chemin[:200]}, status=503)


def apercu_erreur(request, code):
    """Aperçu des pages d'erreur en développement (DEBUG uniquement, voir config/urls.py)"""
    if code == 400:
        return requete_invalide(request)
    if code == 403:
        return echec_csrf(request, "aperçu") if request.GET.get("cause") == "csrf" else acces_refuse(request)
    if code == 429:
        return trop_de_requetes(request, request.GET.get("cause", "debit"))
    if code == 404:
        return page_introuvable(request)
    if code == 500:
        return erreur_serveur(request)
    return page_indisponible(request, request.GET.get("cause", "base"))
