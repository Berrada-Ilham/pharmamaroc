"""
Caractéristiques d'une requête de recherche, utilisées pour surveiller la DÉRIVE DES DONNÉES.

Les mêmes caractéristiques sont calculées :
  - sur le jeu de test (données de RÉFÉRENCE, celles sur lesquelles le modèle a été validé) ;
  - sur les vraies recherches des utilisateurs (données COURANTES, journal de l'API).
Evidently compare ensuite les deux distributions.
Aucune donnée personnelle : seulement le texte tapé, sans identifiant ni adresse IP.
"""
import re

from search import contient_arabe, dosages_requete_mg, preparer_requete


def caracteristiques_requete(requete: str, top1=None) -> dict:
    q = preparer_requete(requete)
    return {
        "requete": requete,
        "longueur": len(requete),
        "nb_mots": len(requete.split()),
        "langue": "arabe" if contient_arabe(requete) else "latin",
        "avec_dosage": int(bool(dosages_requete_mg(q))),
        "avec_chiffre": int(bool(re.search(r"\d", requete))),
        "top1_famille_forme": (str(top1.get("forme", "")).split(" ")[0].lower() if top1 is not None else "aucun"),
        "top1_type": (str(top1.get("type_libelle", "")) if top1 is not None else "aucun"),
    }
