"""
Emballage MLflow (pyfunc) du moteur de recherche, au format "modèle à partir du code".

MLflow enregistre CE FICHIER (et non un objet Python sérialisé) : le modèle se recharge
donc sur n'importe quelle machine ou version de Python (PC, conteneur Docker, serveur).
Le moteur à utiliser est passé par `model_config={"moteur": "hybride"}`.

Utilisation (API) :
    model = mlflow.pyfunc.load_model("models:/pharmamaroc-recherche@champion")
    model.predict(pd.DataFrame({"requete": ["doliprane 1000"]}))
"""
import mlflow
import mlflow.pyfunc
import pandas as pd

COLONNES_SORTIE = ["requete", "rang", "code", "nom", "dci", "dosage_norm", "unite_norm",
                   "forme", "type_libelle", "ppv", "taux_remb", "cle_equivalence"]


class ModeleRecherche(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        from search import MOTEURS
        config = dict(context.model_config or {})
        self.k = int(config.pop("k", 10))
        moteur = config.pop("moteur", "hybride")
        corpus = pd.read_parquet(context.artifacts["corpus"])
        self.moteur = MOTEURS[moteur](**config).fit(corpus)

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:
        k = int((params or {}).get("k", self.k))
        sorties = [self.moteur.resultats(q, k).assign(requete=q)[COLONNES_SORTIE]
                   for q in model_input["requete"].astype(str)]
        if not sorties:
            return pd.DataFrame(columns=COLONNES_SORTIE)
        return pd.concat(sorties, ignore_index=True)


mlflow.models.set_model(ModeleRecherche())
