# ---------------------------------------------------------------
# PharmaMaroc API - image Docker
# Construire : docker build -t pharmamaroc-api .
# Lancer     : docker run -p 8000:8000 pharmamaroc-api
# ---------------------------------------------------------------
FROM python:3.12-slim

# Pas de fichiers .pyc, logs affichés immédiatement
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    MODEL_URI=/app/models/champion \
    DATA_DIR=/app/data/processed \
    FEEDBACK_DIR=/app/data/feedback

WORKDIR /app

# 1. Dépendances d'abord : cette couche reste en cache tant que requirements-api.txt ne change pas
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

# 2. Code, modèle champion et données nettoyées
COPY src/ src/
COPY api/ api/
COPY web/ web/
COPY models/champion/ models/champion/
COPY data/processed/medicaments.parquet data/processed/etablissements.parquet data/processed/

# 3. Utilisateur non-root (bonne pratique de sécurité)
RUN useradd --create-home appuser && mkdir -p data/feedback && chown -R appuser /app
USER appuser

EXPOSE 8000

# Docker vérifie toutes les 30 s que l'API répond
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
