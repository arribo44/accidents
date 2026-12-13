"""
Lecture et validation des filtres passés dans l'URL (GET).

Les filtres étant dans l'URL, toute vue est partageable par simple lien.
Seules les valeurs présentes dans la base sont retenues : une valeur inconnue
est ignorée, elle n'atteint jamais le SQL.
"""

from dataclasses import dataclass, field
from urllib.parse import urlencode

# Critères portant sur l'accident : paramètre d'URL -> (colonne de la table accidents, libellé)
CRITERES = {
    "agg": ("agg", "Milieu"),
    "catr": ("catr", "Type de route"),
    "lum": ("lum", "Luminosité"),
    "atm": ("atm", "Conditions atmosphériques"),
    "grav": ("gravite", "Gravité de l'accident"),
}

# Mesures proposées pour la carte et les classements : code -> (libellé, colonne d'agrégat)
MESURES = {
    "accidents": ("Accidents corporels", "accidents"),
    "tues": ("Personnes tuées", "tues"),
    "blesses_hosp": ("Blessés hospitalisés", "blesses_hosp"),
    "victimes": ("Victimes (tués et blessés)", "victimes"),
    "indice": ("Tués pour 100 accidents", "indice"),
}
MESURE_DEFAUT = "tues"


@dataclass(frozen=True)
class Filtres:
    annees: tuple
    regions: tuple = ()
    deps: tuple = ()
    criteres: tuple = ()   # ((paramètre, (codes…)), …) pour les seuls critères renseignés
    avertissements: tuple = field(default=(), compare=False, hash=False)

    @property
    def complet(self):
        """Au moins une année : sinon aucune donnée n'est sélectionnée"""
        return bool(self.annees)

    def codes(self, parametre):
        return dict(self.criteres).get(parametre, ())

    def parametres(self):
        """Liste (clé, valeur) pour reconstruire l'URL de cette sélection"""
        p = [("f", "1")]
        p += [("annee", a) for a in self.annees]
        p += [("region", r) for r in self.regions]
        p += [("dep", d) for d in self.deps]
        for parametre, codes in self.criteres:
            p += [(parametre, c) for c in codes]
        return p

    def query_string(self):
        return urlencode(self.parametres())


def lire_filtres(get, options):
    """Construit un objet Filtres à partir de request.GET.

    Sans le paramètre f=1 (première visite), toutes les années sont retenues.
    """
    soumis = get.get("f") == "1"

    def valeurs(nom, autorisees):
        demandees = set(get.getlist(nom))
        return tuple(v for v in autorisees if str(v) in demandees)

    annees = valeurs("annee", options["annees"]) if soumis else tuple(options["annees"])
    regions = valeurs("region", [r["code"] for r in options["regions"]])
    deps_dispo = [d["dep"] for d in options["deps"] if not regions or d["region"] in regions]
    deps = valeurs("dep", deps_dispo)
    criteres = []
    for parametre, (variable, _) in CRITERES.items():
        codes = valeurs(parametre, list(options["nomenclatures"][variable]))
        # Toutes les modalités cochées : équivaut à ne pas filtrer (et garde les valeurs non renseignées)
        if codes and len(codes) < len(options["nomenclatures"][variable]):
            criteres.append((parametre, codes))
    return Filtres(annees=annees, regions=regions, deps=deps, criteres=tuple(criteres))


def resume(f, options):
    """Description courte de la sélection, pour l'aide sous les filtres et les exports"""
    parties = []
    if len(f.annees) == len(options["annees"]):
        parties.append(f"{options['annees'][0]}-{options['annees'][-1]}")
    elif len(f.annees) <= 3:
        parties.append(", ".join(str(a) for a in f.annees))
    else:
        parties.append(f"{len(f.annees)} années")
    if f.deps:
        parties.append(f"{len(f.deps)} département(s)")
    elif f.regions:
        parties.append(f"{len(f.regions)} région(s)")
    else:
        parties.append("toute la France")
    for parametre, codes in f.criteres:
        libelle = CRITERES[parametre][1].lower()
        parties.append(f"{libelle} : {len(codes)} choix")
    return ", ".join(parties)
