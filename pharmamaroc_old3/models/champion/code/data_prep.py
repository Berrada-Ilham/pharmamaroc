"""
PharmaMaroc - Préparation des données (phase 1).

Fonctions de chargement et de nettoyage des trois sources data.gov.ma :
  - Référentiel des médicaments (CNOPS)
  - Liste des hôpitaux par région et province (2022)
  - Établissements de soins de santé primaire (2022)

Le même code est utilisé par le notebook d'exploration et, plus tard,
par le pipeline MLOps (DVC / Prefect), pour garantir la reproductibilité.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Utilitaires texte
# ---------------------------------------------------------------------------

def normaliser_texte(s: str | float) -> str:
    """Majuscules, sans accents, espaces simples. Sert aux clés et à la recherche."""
    if pd.isna(s):
        return ""
    s = str(s).replace("µ", "MC").replace("μ", "MC")  # micro (µ) -> MC, avant NFKD
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.upper()
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def normaliser_dosage(s: str | float) -> str:
    """'240 / 3,2' -> '240/3.2' ; valeurs manquantes -> ''."""
    if pd.isna(s):
        return ""
    s = str(s).replace(",", ".")
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s+", " ", s).strip()
    # 500.0 -> 500
    return "/".join(re.sub(r"\.0+$", "", p) for p in s.split("/"))


# ---------------------------------------------------------------------------
# Familles de formes (affichage et analyse uniquement)
# ---------------------------------------------------------------------------
# Règle de sécurité : l'équivalence générique utilise la FORME EXACTE,
# jamais la famille (un comprimé LP n'est pas interchangeable avec un comprimé simple).
FAMILLES_FORME = [
    ("INJECTABLE", "Injectable / perfusion"),
    ("PERFUSION", "Injectable / perfusion"),
    ("COMPRIME", "Comprimé"),
    ("GELULE", "Gélule"),
    ("CAPSULE", "Gélule"),
    ("SIROP", "Buvable (sirop, solution, suspension)"),
    ("BUVABLE", "Buvable (sirop, solution, suspension)"),
    ("SACHET", "Buvable (sirop, solution, suspension)"),
    ("SUPPOSITOIRE", "Suppositoire / voie rectale"),
    ("RECTAL", "Suppositoire / voie rectale"),
    ("COLLYRE", "Ophtalmique / auriculaire"),
    ("OPHTALM", "Ophtalmique / auriculaire"),
    ("AURICULAIRE", "Ophtalmique / auriculaire"),
    ("CREME", "Cutané (crème, gel, pommade)"),
    ("POMMADE", "Cutané (crème, gel, pommade)"),
    ("GEL", "Cutané (crème, gel, pommade)"),
    ("LOTION", "Cutané (crème, gel, pommade)"),
    ("CUTANE", "Cutané (crème, gel, pommade)"),
    ("INHAL", "Inhalation / nasal"),
    ("NASAL", "Inhalation / nasal"),
    ("AEROSOL", "Inhalation / nasal"),
]


def famille_forme(forme: str) -> str:
    f = normaliser_texte(forme)
    for motif, famille in FAMILLES_FORME:
        if motif in f:
            return famille
    return "Autre"


# ---------------------------------------------------------------------------
# Présentation -> nombre d'unités (pour comparer des boîtes de tailles différentes)
# ---------------------------------------------------------------------------
_RE_UNITES = re.compile(
    r"\b(\d+)\s+(COMPRIME|GELULE|CAPSULE|SACHET|SUPPOSITOIRE|AMPOULE|"
    r"FLACON|SERINGUE|OVULE|STYLO|UNIDOSE|DOSE|POCHE|PATCH|DISPOSITIF)"
)


def unites_conditionnement(presentation: str) -> tuple[float, str]:
    """'1 BOITE 30 COMPRIME' -> (30, 'COMPRIME') ; '1 FLACON 60 ML' -> (1, 'FLACON 60 ML').

    Le type d'unité est renvoyé pour ne comparer des prix unitaires
    qu'entre conditionnements de même nature (un sachet ne se compare pas à un flacon).
    """
    p = normaliser_texte(presentation)
    p_sans_boite = re.sub(r"^\d+\s+BOITES?\s+", "", p)  # ignore le "1 BOITE" initial
    m = _RE_UNITES.search(p_sans_boite)
    if m and m.group(2) not in ("FLACON", "POCHE"):
        return float(m.group(1)), m.group(2)
    m = re.match(r"^(?:1 BOITE )?(\d+) (FLACON|TUBE|POCHE)S? ?(\d+(?:\.\d+)? ?(?:ML|L|G))?", p)
    if m:  # flacon/tube : l'unité inclut le volume, sinon 60 ml et 120 ml seraient mélangés
        return float(m.group(1)), f"{m.group(2)} {m.group(3) or ''}".strip()
    return np.nan, ""


def nb_unites(presentation: str) -> float:
    return unites_conditionnement(presentation)[0]


# ---------------------------------------------------------------------------
# 1. Référentiel des médicaments
# ---------------------------------------------------------------------------

def charger_medicaments(chemin: str | Path) -> pd.DataFrame:
    df = pd.read_excel(chemin, dtype={"CODE": str})
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.rename(columns={"dci1": "dci", "dosage1": "dosage", "unite_dosage1": "unite_dosage",
                            "princeps_generique": "type", "taux_remboursement": "taux_remb"})

    for c in ["nom", "dci", "unite_dosage", "forme", "presentation", "type"]:
        df[c] = df[c].astype("string").str.strip()

    df["dosage_norm"] = df["dosage"].map(normaliser_dosage)
    df["unite_norm"] = df["unite_dosage"].map(normaliser_texte).str.replace(" ", "", regex=False)
    df["dci_norm"] = df["dci"].map(normaliser_texte)
    df["forme_norm"] = df["forme"].map(normaliser_texte)
    df["famille_forme"] = df["forme"].map(famille_forme)
    df["type_libelle"] = df["type"].map({"P": "Princeps", "G": "Générique"})
    df["taux_remb"] = df["taux_remb"].str.rstrip("%").astype(int)
    df["nb_molecules"] = df["dci_norm"].str.count("/") + 1

    # Prix : 0 DH = prix non renseigné (et non un médicament gratuit)
    for c in ["ppv", "ph", "prix_br"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df[f"{c}_manquant"] = df[c].eq(0) | df[c].isna()
    uc = df["presentation"].map(unites_conditionnement)
    df["nb_unites"] = uc.str[0]
    df["type_unite"] = uc.str[1]
    df["ppv_unitaire"] = np.where(
        (~df["ppv_manquant"]) & (df["nb_unites"] > 0), df["ppv"] / df["nb_unites"], np.nan
    )

    # Clé d'équivalence stricte : même(s) molécule(s), même dosage, même unité, même forme exacte
    df["cle_equivalence"] = (
        df["dci_norm"] + " | " + df["dosage_norm"] + " " + df["unite_norm"] + " | " + df["forme_norm"]
    )
    df["dosage_connu"] = df["dosage_norm"].ne("")

    # Texte indexé par le futur moteur de recherche
    df["texte_recherche"] = (
        df["nom"].map(normaliser_texte) + " " + df["dci_norm"] + " "
        + df["dosage_norm"] + " " + df["unite_norm"] + " " + df["forme_norm"]
    ).str.replace(r"\s+", " ", regex=True).str.strip()
    return df


def groupes_equivalence(med: pd.DataFrame) -> pd.DataFrame:
    """Un groupe = produits strictement équivalents (dosage connu uniquement)."""
    d = med[med["dosage_connu"]]
    g = d.groupby("cle_equivalence").agg(
        dci=("dci", "first"), dosage=("dosage_norm", "first"), unite=("unite_norm", "first"),
        forme=("forme", "first"), famille_forme=("famille_forme", "first"),
        nb_produits=("nom", "size"),
        nb_princeps=("type", lambda s: int((s == "P").sum())),
        nb_generiques=("type", lambda s: int((s == "G").sum())),
    ).reset_index()
    g["princeps_et_generique"] = (g["nb_princeps"] > 0) & (g["nb_generiques"] > 0)
    return g


def economies_generiques(med: pd.DataFrame) -> pd.DataFrame:
    """
    Pour chaque groupe contenant un princeps ET un générique (prix connus) :
    compare le princeps le moins cher au générique le moins cher, au prix par unité
    (ou par boîte quand le nombre d'unités est inconnu).
    """
    d = med[med["dosage_connu"] & ~med["ppv_manquant"]].copy()
    d["prix_comparable"] = d["ppv_unitaire"].fillna(d["ppv"])
    d["base"] = np.where(d["ppv_unitaire"].notna(), "par " + d["type_unite"].str.lower(),
                         "par boîte")
    lignes = []
    for cle, grp in d.groupby("cle_equivalence"):
        # On ne compare que des prix exprimés sur la même base
        for base, sous in grp.groupby("base"):
            p, g = sous[sous["type"] == "P"], sous[sous["type"] == "G"]
            if p.empty or g.empty:
                continue
            pmin = p.loc[p["prix_comparable"].idxmin()]
            gmin = g.loc[g["prix_comparable"].idxmin()]
            lignes.append({
                "cle_equivalence": cle, "dci": pmin["dci"], "forme": pmin["forme"],
                "dosage": f'{pmin["dosage_norm"]} {pmin["unite_norm"]}', "base_prix": base,
                "princeps": pmin["nom"], "prix_princeps": pmin["prix_comparable"],
                "generique_moins_cher": gmin["nom"], "prix_generique": gmin["prix_comparable"],
                "nb_generiques": len(g),
            })
    e = pd.DataFrame(lignes)
    e["economie"] = e["prix_princeps"] - e["prix_generique"]
    e["economie_pct"] = 100 * e["economie"] / e["prix_princeps"]
    return e.sort_values("economie_pct", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 2. Hôpitaux et 3. Établissements de soins de santé primaire
# ---------------------------------------------------------------------------
CATEGORIES_HOPITAUX = {
    "HP": "Hôpital provincial/préfectoral", "HR": "Hôpital régional",
    "HIR": "Hôpital interrégional", "HPr": "Hôpital de proximité",
    "HPsyP": "Hôpital psychiatrique provincial", "CRO": "Centre régional d'oncologie",
    "HPsyR": "Hôpital psychiatrique régional", "CPU": "Centre psychiatrique universitaire",
}
CATEGORIES_ESSP = {
    "CSR-1": "Centre de santé rural niveau 1", "CSR-2": "Centre de santé rural niveau 2",
    "CSU-1": "Centre de santé urbain niveau 1", "CSU-2": "Centre de santé urbain niveau 2",
    "DR": "Dispensaire rural", "LSP": "Laboratoire de santé publique",
    "CRSR": "Centre de référence en santé de reproduction",
    "CDTMR": "Centre de diagnostic et de traitement des maladies respiratoires",
}


def _nettoyer_etablissements(df: pd.DataFrame, libelles: dict, type_etab: str) -> pd.DataFrame:
    df = df.iloc[:, :5].dropna(how="all").copy()
    df.columns = ["region", "delegation", "commune", "nom", "categorie"]
    df = df.dropna(subset=["nom", "categorie"])
    for c in df.columns:
        df[c] = df[c].astype("string").str.strip()
    df["municipalite"] = df["commune"].str.contains(r"\(Mun\.\)", regex=True)
    df["commune_nom"] = df["commune"].str.replace(r"\s*\(Mun\.\)", "", regex=True).str.strip()
    df["categorie_libelle"] = df["categorie"].map(libelles).fillna(df["categorie"])
    df["type_etablissement"] = type_etab
    return df.reset_index(drop=True)


def charger_hopitaux(chemin: str | Path) -> pd.DataFrame:
    return _nettoyer_etablissements(pd.read_excel(chemin, header=2), CATEGORIES_HOPITAUX, "Hôpital")


def charger_essp(chemin: str | Path) -> pd.DataFrame:
    return _nettoyer_etablissements(pd.read_excel(chemin, header=3), CATEGORIES_ESSP,
                                    "Soins de santé primaire")
