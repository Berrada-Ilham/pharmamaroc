"""
PharmaMaroc - Moteur de recherche de médicaments (phase 3).

Problème : les utilisateurs écrivent mal ("amoxiciline", "doliprane 1000",
"دوليبران"). Une recherche exacte ne trouve rien. Ce module propose plusieurs
moteurs, comparés objectivement sur un jeu de requêtes de test et suivis dans MLflow :

  exact       recherche "contient le texte" (ce que fait un site classique) : la référence
  tfidf       similarité TF-IDF sur des n-grammes de caractères (tolère les fautes)
  fuzzy       distance d'édition RapidFuzz sur le nom + dosage
  hybride     TF-IDF + fuzzy + empreinte phonétique + translittération arabe + bonus dosage
  embeddings  embeddings multilingues (sentence-transformers), si le modèle est disponible
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from data_prep import normaliser_texte

# ---------------------------------------------------------------------------
# 1. Corpus : un document = un produit (nom + dosage + forme)
# ---------------------------------------------------------------------------
COLONNES_CORPUS = ["code", "nom", "dci", "dosage_norm", "unite_norm", "forme", "famille_forme",
                   "type_libelle", "ppv", "ppv_manquant", "taux_remb", "cle_equivalence"]


def construire_corpus(med: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par (nom, dosage, unité, forme) : les présentations (boîte de 10, de 30…)
    sont regroupées, on garde la moins chère comme représentante."""
    d = med.sort_values(["ppv_manquant", "ppv"])
    corpus = (d.drop_duplicates(["nom", "dosage_norm", "unite_norm", "forme"])[COLONNES_CORPUS]
               .reset_index(drop=True))
    corpus["nom_norm"] = corpus["nom"].map(normaliser_texte)
    corpus["dci_norm"] = corpus["dci"].map(normaliser_texte)
    corpus["texte"] = (corpus["nom_norm"] + " " + corpus["dci_norm"] + " " + corpus["dosage_norm"]
                       + " " + corpus["unite_norm"] + " " + corpus["forme"].map(normaliser_texte)
                       ).str.replace(r"\s+", " ", regex=True).str.strip()
    corpus["dosage_mg"] = [premier_dosage_mg(d, u) for d, u in zip(corpus["dosage_norm"], corpus["unite_norm"])]
    return corpus


# ---------------------------------------------------------------------------
# 2. Normalisation des requêtes : arabe, phonétique, dosage
# ---------------------------------------------------------------------------
ARABE_VERS_LATIN = {
    "ا": "A", "أ": "A", "إ": "I", "آ": "A", "ى": "A", "ة": "A", "ء": "", "ئ": "I", "ؤ": "O",
    "ب": "B", "ت": "T", "ث": "T", "ج": "J", "ح": "H", "خ": "KH", "د": "D", "ذ": "D",
    "ر": "R", "ز": "Z", "س": "S", "ش": "CH", "ص": "S", "ض": "D", "ط": "T", "ظ": "Z",
    "ع": "A", "غ": "G", "ف": "F", "ق": "K", "ك": "K", "ل": "L", "م": "M", "ن": "N",
    "ه": "H", "و": "O", "ي": "I", "پ": "P", "ڤ": "V", "گ": "G",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
}
_RE_ARABE = re.compile(r"[؀-ۿ]")


def contient_arabe(s: str) -> bool:
    return bool(_RE_ARABE.search(s or ""))


def translitterer_arabe(s: str) -> str:
    """'دوليبران' -> 'DOLIBRAN'. Les voyelles courtes ne sont pas écrites en arabe :
    l'empreinte phonétique (consonnes seulement) compense."""
    return "".join(ARABE_VERS_LATIN.get(c, c) for c in s)


_REGLES_PHONETIQUES = [
    (r"PH", "F"), (r"TH", "T"), (r"CH|SH", "#"), (r"QU|Q|CK", "K"), (r"C(?=[EIY])", "S"),
    (r"C", "K"), (r"G(?=[EIY])", "J"), (r"GU", "G"), (r"X", "KS"), (r"P", "B"), (r"V", "F"),
    (r"Z", "S"), (r"W", "O"), (r"H", ""),
]


def empreinte_phonetique(mot: str) -> str:
    """Squelette de consonnes après règles phonétiques du français.
    DOLIPRANE -> DLBRN ; arabe 'DOLIBRAN' -> DLBRN. Les deux se retrouvent."""
    s = mot
    for motif, rempl in _REGLES_PHONETIQUES:
        s = re.sub(motif, rempl, s)
    s = re.sub(r"[AEIOUY]", "", s)
    s = re.sub(r"(.)\1+", r"\1", s)      # lettres doublées
    return s


def empreinte_texte(texte: str) -> str:
    return " ".join(e for e in (empreinte_phonetique(m) for m in re.findall(r"[A-Z]+", texte)) if e)


_FACTEURS_MG = {"MG": 1.0, "G": 1000.0, "MCG": 0.001, "UG": 0.001}
_RE_DOSE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(MCG|MG|G|UG|ML|%|UI)?\b")


def premier_dosage_mg(dosage: str, unite: str) -> float:
    """'500/125', 'MG/MG' -> 500.0 ; '1', 'G' -> 1000.0 ; autres unités -> NaN."""
    if not dosage:
        return np.nan
    try:
        val = float(str(dosage).split("/")[0])
    except ValueError:
        return np.nan
    u = (unite or "").split("/")[0]
    return val * _FACTEURS_MG[u] if u in _FACTEURS_MG else np.nan


def dosages_requete_mg(requete_norm: str) -> list[float]:
    """'AUGMENTIN 1G' -> [1000.0] ; 'GLUCOPHAGE 850' -> [850.0] (sans unité : mg supposé)."""
    out = []
    for val, unite in _RE_DOSE.findall(requete_norm):
        v = float(val.replace(",", "."))
        unite = unite or "MG"
        if unite in _FACTEURS_MG:
            out.append(v * _FACTEURS_MG[unite])
    return out


def preparer_requete(requete: str, translitterer: bool = True) -> str:
    q = translitterer_arabe(requete) if (translitterer and contient_arabe(requete)) else requete
    q = normaliser_texte(q)
    q = re.sub(r"(\d)([A-Z])", r"\1 \2", q)   # '1000MG' -> '1000 MG'
    q = re.sub(r"([A-Z])(\d)", r"\1 \2", q)   # 'AUGMENTIN1G' -> 'AUGMENTIN 1 G'
    return re.sub(r"\s+", " ", q).strip()


# ---------------------------------------------------------------------------
# 3. Les moteurs
# ---------------------------------------------------------------------------
@dataclass
class MoteurRecherche:
    """Interface commune : fit(corpus) puis search(requete, k) -> indices du corpus classés."""
    nom: str = "base"
    params: dict = field(default_factory=dict)

    def fit(self, corpus: pd.DataFrame) -> "MoteurRecherche":
        self.corpus = corpus
        return self

    def search(self, requete: str, k: int = 10) -> list[int]:
        raise NotImplementedError

    def resultats(self, requete: str, k: int = 10) -> pd.DataFrame:
        idx = self.search(requete, k)
        return self.corpus.iloc[idx].assign(rang=range(1, len(idx) + 1))


class MoteurExact(MoteurRecherche):
    def __init__(self):
        super().__init__("exact", {"methode": "contient le texte"})

    def search(self, requete, k=10):
        q = preparer_requete(requete, translitterer=False)
        if not q:
            return []
        masque = self.corpus["texte"].str.contains(re.escape(q), regex=True)
        idx = self.corpus.index[masque]
        return list(self.corpus.loc[idx, "nom_norm"].str.len().sort_values(kind="stable").index[:k])


class MoteurTfidf(MoteurRecherche):
    def __init__(self, ngram=(2, 4)):
        super().__init__("tfidf", {"analyzer": "char_wb", "ngram_range": str(ngram)})
        self.ngram = ngram

    def fit(self, corpus):
        super().fit(corpus)
        # le nom est répété pour peser plus lourd que la forme
        docs = corpus["nom_norm"] + " " + corpus["nom_norm"] + " " + corpus["texte"]
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=self.ngram, sublinear_tf=True)
        self.X = self.vec.fit_transform(docs)
        return self

    def scores(self, q_norm: str) -> np.ndarray:
        return linear_kernel(self.vec.transform([q_norm]), self.X).ravel()

    def search(self, requete, k=10):
        s = self.scores(preparer_requete(requete, translitterer=False))
        return list(np.argsort(-s, kind="stable")[:k])


class MoteurFuzzy(MoteurRecherche):
    def __init__(self, scorer="WRatio"):
        super().__init__("fuzzy", {"scorer": scorer, "champ": "nom + dosage"})
        self.scorer = getattr(fuzz, scorer)

    def fit(self, corpus):
        super().fit(corpus)
        self.choix = (corpus["nom_norm"] + " " + corpus["dosage_norm"] + " " + corpus["unite_norm"]).tolist()
        return self

    def search(self, requete, k=10):
        q = preparer_requete(requete, translitterer=False)
        res = process.extract(q, self.choix, scorer=self.scorer, limit=k)
        return [i for _, _, i in res]


class MoteurHybride(MoteurRecherche):
    """Candidats = TF-IDF ∪ phonétique ; re-classement par score pondéré."""

    def __init__(self, w_tfidf=0.40, w_fuzzy=0.30, w_phon=0.30, bonus_dosage=0.25, n_candidats=150):
        super().__init__("hybride", dict(w_tfidf=w_tfidf, w_fuzzy=w_fuzzy, w_phon=w_phon,
                                         bonus_dosage=bonus_dosage, n_candidats=n_candidats,
                                         translitteration_arabe=True))
        self.w = (w_tfidf, w_fuzzy, w_phon)
        self.bonus_dosage, self.n = bonus_dosage, n_candidats

    def fit(self, corpus):
        super().fit(corpus)
        self.tfidf = MoteurTfidf().fit(corpus)
        self.nom_dci = (corpus["nom_norm"] + " " + corpus["dci_norm"]).tolist()
        self.phon = (corpus["nom_norm"].map(empreinte_texte) + " | "
                     + corpus["dci_norm"].map(empreinte_texte)).tolist()
        self.dosage_mg = corpus["dosage_mg"].to_numpy()
        return self

    def search(self, requete, k=10):
        q = preparer_requete(requete, translitterer=True)
        if not q:
            return []
        q_mots = re.sub(r"\d+(?:\.\d+)?|\b(MCG|MG|G|ML|UI)\b", " ", q).strip() or q
        q_phon = empreinte_texte(q_mots)

        s_tfidf = self.tfidf.scores(q)
        cand = set(np.argsort(-s_tfidf)[: self.n])
        if q_phon:
            cand |= {i for _, _, i in process.extract(q_phon, self.phon, scorer=fuzz.partial_ratio,
                                                       limit=self.n)}
        cand = np.fromiter(cand, dtype=int)

        f = np.array([fuzz.WRatio(q_mots, self.nom_dci[i]) for i in cand]) / 100
        p = (np.array([fuzz.partial_ratio(q_phon, self.phon[i]) for i in cand]) / 100
             if q_phon else np.zeros(len(cand)))
        score = self.w[0] * s_tfidf[cand] + self.w[1] * f + self.w[2] * p

        doses = dosages_requete_mg(q)
        if doses:  # bonus si le dosage demandé correspond
            dm = self.dosage_mg[cand]
            score += self.bonus_dosage * np.isin(np.round(dm, 3), np.round(doses, 3))
        ordre = np.argsort(-score, kind="stable")[:k]
        return [int(cand[i]) for i in ordre]


class MoteurEmbeddings(MoteurRecherche):
    """Embeddings multilingues. Nécessite d'avoir téléchargé le modèle (connexion Internet)."""

    def __init__(self, modele="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"):
        super().__init__("embeddings", {"modele": modele})
        self.modele_nom = modele

    def fit(self, corpus):
        from sentence_transformers import SentenceTransformer
        super().fit(corpus)
        self.modele = SentenceTransformer(self.modele_nom)
        self.E = self.modele.encode(corpus["texte"].tolist(), batch_size=128,
                                    normalize_embeddings=True, show_progress_bar=False)
        return self

    def search(self, requete, k=10):
        q = self.modele.encode([requete], normalize_embeddings=True)[0]
        return list(np.argsort(-(self.E @ q))[:k])


MOTEURS = {"exact": MoteurExact, "tfidf": MoteurTfidf, "fuzzy": MoteurFuzzy,
           "hybride": MoteurHybride, "embeddings": MoteurEmbeddings}


# ---------------------------------------------------------------------------
# 4. Évaluation
# ---------------------------------------------------------------------------
def est_pertinent(ligne_corpus: pd.Series, req: pd.Series) -> bool:
    """Règle de pertinence d'un résultat pour une requête du jeu de test."""
    if req["type_cible"] == "dci":
        ok = ligne_corpus["dci_norm"] == req["cible"]
    else:  # nom commercial : le nom du produit commence par la marque demandée
        nom = ligne_corpus["nom_norm"]
        ok = nom == req["cible"] or nom.startswith(req["cible"] + " ")
    if ok and pd.notna(req.get("dosage_mg")):
        ok = bool(np.isclose(ligne_corpus["dosage_mg"], req["dosage_mg"]))
    return bool(ok)


def evaluer(moteur: MoteurRecherche, requetes: pd.DataFrame, k: int = 10) -> pd.DataFrame:
    """Une ligne par requête : rang du premier résultat pertinent (NaN si absent) et latence."""
    lignes = []
    for _, r in requetes.iterrows():
        t0 = time.perf_counter()
        idx = moteur.search(r["requete"], k)
        ms = 1000 * (time.perf_counter() - t0)
        rang = next((i + 1 for i, j in enumerate(idx) if est_pertinent(moteur.corpus.iloc[j], r)), np.nan)
        top1 = moteur.corpus.iloc[idx[0]]["nom"] if idx else ""
        lignes.append({**r.to_dict(), "rang": rang, "latence_ms": ms, "top1": top1})
    return pd.DataFrame(lignes)


def metriques(res: pd.DataFrame) -> dict:
    rang = res["rang"]
    return {
        "recall_at_1": float((rang <= 1).mean()),
        "recall_at_5": float((rang <= 5).mean()),
        "recall_at_10": float((rang <= 10).mean()),
        "mrr_at_10": float((1 / rang).fillna(0).mean()),
        "latence_p50_ms": float(res["latence_ms"].median()),
        "latence_p95_ms": float(res["latence_ms"].quantile(0.95)),
    }
