"""
Construit le jeu de requêtes de test du moteur de recherche : data/eval/requetes_test.csv

Deux parties :
  1. Requêtes écrites à la main : fautes réalistes, écriture arabe, molécules, dosages courants.
  2. Requêtes générées automatiquement (graine fixe = reproductible) sur 40 marques tirées au sort :
     minuscules, 1 faute de frappe, 2 fautes de frappe, nom + dosage.

Colonnes : requete, categorie, type_cible (nom|dci), cible (texte normalisé), dosage_mg (optionnel)
Ce fichier est versionné avec DVC : toute modification change son empreinte (md5) dans MLflow.
"""
import random
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
from data_prep import normaliser_texte  # noqa: E402
from search import construire_corpus  # noqa: E402

import yaml  # noqa: E402
_P = yaml.safe_load((RACINE / "params.yaml").read_text(encoding="utf-8"))["eval_set"]
GRAINE = _P["graine"]
N_MARQUES = _P["n_marques_generees"]

# (requete, categorie, type_cible, cible, dosage_mg)
MANUELLES = [
    # --- Fautes "phonétiques" réalistes (on écrit comme on entend)
    ("dolipran", "phonetique", "nom", "DOLIPRANE", None),
    ("doliprene", "phonetique", "nom", "DOLIPRANE", None),
    ("ogmentin", "phonetique", "nom", "AUGMENTIN", None),
    ("augmantin", "phonetique", "nom", "AUGMENTIN", None),
    ("amoxile", "phonetique", "nom", "AMOXIL", None),
    ("clamoxil", "phonetique", "nom", "CLAMOXYL", None),
    ("voltaren", "phonetique", "nom", "VOLTARENE", None),
    ("voltarenne", "phonetique", "nom", "VOLTARENE", None),
    ("glucofage", "phonetique", "nom", "GLUCOPHAGE", None),
    ("spasfone", "phonetique", "nom", "SPASFON", None),
    ("smekta", "phonetique", "nom", "SMECTA", None),
    ("zitromax", "phonetique", "nom", "ZITHROMAX", None),
    ("ciproxin", "phonetique", "nom", "CIPROXINE", None),
    ("efferalgane", "phonetique", "nom", "EFFERALGAN", None),
    ("lasilixe", "phonetique", "nom", "LASILIX", None),
    ("kardegik", "phonetique", "nom", "KARDEGIC", None),
    ("ventolin", "phonetique", "nom", "VENTOLINE", None),
    ("seretid", "phonetique", "nom", "SERETIDE", None),
    ("profenide", "phonetique", "nom", "PROFENID", None),
    ("flagil", "phonetique", "nom", "FLAGYL", None),
    ("diamikron", "phonetique", "nom", "DIAMICRON", None),
    ("coversil", "phonetique", "nom", "COVERSYL", None),
    ("zirtec", "phonetique", "nom", "ZYRTEC", None),
    ("clarityn", "phonetique", "nom", "CLARITYNE", None),
    ("levotirox", "phonetique", "nom", "LEVOTHYROX", None),
    ("maxilaze", "phonetique", "nom", "MAXILASE", None),
    ("motilium sirop", "phonetique", "nom", "MOTILIUM", None),
    ("primperane", "phonetique", "nom", "PRIMPERAN", None),
    ("debridate", "phonetique", "nom", "DEBRIDAT", None),
    ("gaviscone", "phonetique", "nom", "GAVISCON", None),
    # --- Écriture arabe (translittération des noms commerciaux)
    ("دوليبران", "arabe", "nom", "DOLIPRANE", None),
    ("اوغمنتين", "arabe", "nom", "AUGMENTIN", None),
    ("أموكسيل", "arabe", "nom", "AMOXIL", None),
    ("كلاموكسيل", "arabe", "nom", "CLAMOXYL", None),
    ("فولتارين", "arabe", "nom", "VOLTARENE", None),
    ("بانادول", "arabe", "nom", "PANADOL", None),
    ("غلوكوفاج", "arabe", "nom", "GLUCOPHAGE", None),
    ("سبازفون", "arabe", "nom", "SPASFON", None),
    ("سميكتا", "arabe", "nom", "SMECTA", None),
    ("زيتروماكس", "arabe", "nom", "ZITHROMAX", None),
    ("فلاجيل", "arabe", "nom", "FLAGYL", None),
    ("موتيليوم", "arabe", "nom", "MOTILIUM", None),
    ("أسبيجيك", "arabe", "nom", "ASPEGIC", None),
    ("بريمبيران", "arabe", "nom", "PRIMPERAN", None),
    ("فنتولين", "arabe", "nom", "VENTOLINE", None),
    ("غافيسكون", "arabe", "nom", "GAVISCON", None),
    ("تاهور", "arabe", "nom", "TAHOR", None),
    ("ليفوتيروكس", "arabe", "nom", "LEVOTHYROX", None),
    ("باراسيتامول", "arabe", "dci", "PARACETAMOL", None),
    ("أموكسيسيلين", "arabe", "dci", "AMOXICILLINE", None),
    # --- Recherche par molécule (le patient lit la DCI sur l'ordonnance)
    ("paracetamol", "molecule", "dci", "PARACETAMOL", None),
    ("paracétamol", "molecule", "dci", "PARACETAMOL", None),
    ("amoxicilline", "molecule", "dci", "AMOXICILLINE", None),
    ("amoxiciline", "molecule", "dci", "AMOXICILLINE", None),
    ("amoxicilline acide clavulanique", "molecule", "dci", "AMOXICILLINE / ACIDE CLAVULANIQUE", None),
    ("omeprazol", "molecule", "dci", "OMEPRAZOLE", None),
    ("metformine", "molecule", "dci", "METFORMINE", None),
    ("ibuprofene", "molecule", "dci", "IBUPROFENE", None),
    ("diclofenac", "molecule", "dci", "DICLOFENAC", None),
    ("azithromycine", "molecule", "dci", "AZITHROMYCINE", None),
    ("ciprofloxacine", "molecule", "dci", "CIPROFLOXACINE", None),
    ("amlodipine", "molecule", "dci", "AMLODIPINE", None),
    ("atorvastatine", "molecule", "dci", "ATORVASTATINE", None),
    ("fluconazol", "molecule", "dci", "FLUCONAZOLE", None),
    ("ceftriaxone", "molecule", "dci", "CEFTRIAXONE", None),
    # --- Nom + dosage, comme on le demande au comptoir
    ("doliprane 1000", "nom_dosage", "nom", "DOLIPRANE", 1000),
    ("doliprane 500", "nom_dosage", "nom", "DOLIPRANE", 500),
    ("augmentin 1g", "nom_dosage", "nom", "AUGMENTIN", 1000),
    ("glucophage 850", "nom_dosage", "nom", "GLUCOPHAGE", 850),
    ("tahor 20mg", "nom_dosage", "nom", "TAHOR", 20),
    ("amlor 5", "nom_dosage", "nom", "AMLOR", 5),
    ("mopral 20", "nom_dosage", "nom", "MOPRAL", 20),
    ("clamoxyl 1 g", "nom_dosage", "nom", "CLAMOXYL", 1000),
    ("inexium 40", "nom_dosage", "nom", "INEXIUM", 40),
    ("levothyrox 50", "nom_dosage", "nom", "LEVOTHYROX", 0.05),
    ("brufen 400", "nom_dosage", "nom", "BRUFEN", 400),
    ("coversyl 8mg", "nom_dosage", "nom", "COVERSYL", 8),
]


def faute(mot: str, rng: random.Random, n: int = 1) -> str:
    """Applique n fautes de frappe (suppression, remplacement, inversion, ajout), jamais sur la 1re lettre."""
    lettres = "abcdefghijklmnopqrstuvwxyz"
    for _ in range(n):
        if len(mot) < 4:
            break
        i = rng.randrange(1, len(mot) - 1)
        op = rng.choice(["suppr", "rempl", "inv", "ajout"])
        if op == "suppr":
            mot = mot[:i] + mot[i + 1:]
        elif op == "rempl":
            mot = mot[:i] + rng.choice(lettres) + mot[i + 1:]
        elif op == "inv":
            mot = mot[:i] + mot[i + 1] + mot[i] + mot[i + 2:]
        else:
            mot = mot[:i] + rng.choice(lettres) + mot[i:]
    return mot


def generer_synthetiques(corpus: pd.DataFrame, n_marques: int = N_MARQUES) -> list[tuple]:
    rng = random.Random(GRAINE)
    mots_dci = set(" ".join(corpus["dci_norm"]).replace("/", " ").split())
    corpus = corpus.assign(marque=corpus["nom_norm"].str.split().str[0])
    marques = sorted({m for m in corpus["marque"]
                      if re.fullmatch(r"[A-Z]{5,}", m) and m not in mots_dci})
    deja = {c for _, _, t, c, _ in MANUELLES if t == "nom"}
    marques = [m for m in marques if m not in deja]
    choisies = rng.sample(marques, n_marques)
    out = []
    for m in choisies:
        bas = m.lower()
        out += [(bas, "minuscules", "nom", m, None),
                (faute(bas, rng, 1), "faute_1", "nom", m, None),
                (faute(bas, rng, 2), "faute_2", "nom", m, None)]
        prods = corpus[(corpus["marque"] == m) & corpus["dosage_mg"].notna()]
        if len(prods):
            p = prods.iloc[rng.randrange(len(prods))]
            dose = p["dosage_norm"].split("/")[0]
            unite = p["unite_norm"].split("/")[0].lower()
            out.append((f"{bas} {dose} {unite}", "nom_dosage", "nom", m, p["dosage_mg"]))
    return out


def main():
    med = pd.read_parquet(RACINE / "data" / "processed" / "medicaments.parquet")
    corpus = construire_corpus(med)
    lignes = MANUELLES + generer_synthetiques(corpus)
    df = pd.DataFrame(lignes, columns=["requete", "categorie", "type_cible", "cible", "dosage_mg"])
    df["source"] = ["manuelle"] * len(MANUELLES) + ["generee"] * (len(df) - len(MANUELLES))
    df["cible"] = df["cible"].map(normaliser_texte)

    # Contrôle : chaque requête doit avoir au moins une bonne réponse dans le corpus
    from search import est_pertinent
    orphelines = [r.requete for _, r in df.iterrows()
                  if not any(est_pertinent(c, r) for _, c in corpus.iterrows())]
    if orphelines:
        raise SystemExit(f"Requêtes sans réponse possible : {orphelines}")

    sortie = RACINE / "data" / "eval" / "requetes_test.csv"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(sortie, index=False, encoding="utf-8")
    print(f"{len(df)} requêtes -> {sortie}")
    print(df["categorie"].value_counts().to_string())


if __name__ == "__main__":
    main()
