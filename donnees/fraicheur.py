"""
Vérification de la fraîcheur des données auprès de data.gouv.fr.

Les fichiers ayant servi à construire la base (table fichiers_sources) sont comparés
aux ressources publiées (client partagé donnees.datagouv, réponse mise en cache) :
même ressource, même date de modification et, quand data.gouv.fr la publie, même
empreinte SHA-1. L'affichage des pages n'attend jamais data.gouv.fr.
"""

from django.conf import settings

from . import datagouv, requetes


def etat_fichiers(jeu):
    """{(année, rubrique): statut} : a_jour, modifie, nouveau (publié mais absent de la base)"""
    locaux = {(int(r.annee), r.rubrique): r for r in requetes.fichiers_sources().itertuples()}
    etats = {}
    for cle, ressource in datagouv.fichiers_annuels(jeu).items():
        local = locaux.get(cle)
        if local is None:
            etats[cle] = "nouveau"
        elif ressource.sha1 and local.sha1:
            etats[cle] = "a_jour" if ressource.sha1 == local.sha1 else "modifie"
        else:
            identique = ressource.id == local.resource_id and ressource.maj_complete == local.last_modified
            etats[cle] = "a_jour" if identique else "modifie"
    return etats


def verifier():
    meta = requetes.metadonnees()
    local = {"construction": meta.get("date_construction"), "annee_max": meta.get("annee_max"),
             "nb_fichiers": meta.get("nb_fichiers")}
    if not settings.DATAGOUV_VERIFIER:
        return {"statut": "desactive", "local": local}
    try:
        jeu, perime = datagouv.jeu_de_donnees()
    except datagouv.DataGouvIndisponible:
        return {"statut": "inconnu", "local": local}

    etats = etat_fichiers(jeu)
    differents = sorted(f"{a} {r}" for (a, r), s in etats.items() if s != "a_jour")
    statut = "a_jour" if etats and not differents else ("nouvelle_version" if differents else "inconnu")
    return {"statut": statut, "local": local, "differents": differents[:12], "nb_differents": len(differents),
            "liste_ancienne": perime}
