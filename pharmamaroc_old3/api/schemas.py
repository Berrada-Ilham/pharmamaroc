"""Formats des réponses de l'API (documentés automatiquement dans /docs)."""
from pydantic import BaseModel, Field

AVERTISSEMENT = ("Information uniquement. Ne changez jamais de traitement sans l'avis de votre "
                 "médecin ou pharmacien. Prix issus du référentiel CNOPS (2014), susceptibles "
                 "d'avoir changé.")


class Medicament(BaseModel):
    code: str
    nom: str
    dci: str | None = None
    dosage: str | None = Field(None, description="Dosage normalisé, ex. 500/125")
    unite: str | None = Field(None, description="Unité du dosage, ex. MG/MG")
    forme: str | None = None
    type: str | None = Field(None, description="Princeps ou Générique")
    ppv: float | None = Field(None, description="Prix public de vente (DH), null si non renseigné")
    ph: float | None = Field(None, description="Prix hôpital (DH)")
    presentation: str | None = None
    taux_remboursement: int | None = None
    conditionnement: str | None = Field(None, description="Type d'unité de la boîte : comprime, gelule, flacon 60 ml…")


class ResultatRecherche(Medicament):
    rang: int
    nb_equivalents: int = Field(0, description="Autres produits strictement équivalents")


class ReponseRecherche(BaseModel):
    requete: str
    nb_resultats: int
    resultats: list[ResultatRecherche]
    modele_version: str
    avertissement: str = AVERTISSEMENT


class Equivalent(Medicament):
    ppv_unitaire: float | None = Field(None, description="Prix par unité (comprimé, gélule…)")
    economie_par_unite: float | None = Field(None, description="DH économisés par unité vs le produit demandé")
    economie_pct: float | None = None
    est_le_produit_demande: bool = False


class ReponseEquivalents(BaseModel):
    produit: Medicament
    regle: str = "Même molécule, même dosage, même forme exacte"
    nb_equivalents: int
    equivalents: list[Equivalent]
    moins_cher: Equivalent | None = None
    avertissement: str = AVERTISSEMENT


class Etablissement(BaseModel):
    nom: str
    type_etablissement: str
    categorie: str
    categorie_libelle: str
    region: str
    delegation: str
    commune: str


class ReponseEtablissements(BaseModel):
    nb_resultats: int
    etablissements: list[Etablissement]
    note: str = "Localisation au niveau de la commune (adresse précise non fournie par la source)."


class Feedback(BaseModel):
    requete: str = Field(..., min_length=1, max_length=200)
    code: str = Field(..., description="Code du médicament cliqué")
    utile: bool = Field(..., description="true = 👍, false = 👎")


class Sante(BaseModel):
    statut: str
    modele: dict
    nb_medicaments: int
    nb_etablissements: int
