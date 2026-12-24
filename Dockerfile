FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    ICU_GUARD_HOST=0.0.0.0

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py multilabel_cohort.csv ./
COPY dashboard ./dashboard
COPY severity_agent ./severity_agent
COPY hl7_simulator ./hl7_simulator
COPY model_artifacts_v2 ./model_artifacts_v2
COPY training ./training

# The GitHub snapshot contains text artifacts only; regenerate the four
# binary model pipelines deterministically from the cohort during build.
RUN if [ ! -f model_artifacts_v2/mortality_pipeline.pkl ]; then python training/train.py; fi

# Precompute the cohort tier cache in the image so the first homepage
# request does not recompute tiers for all patients on the runtime CPU.
RUN python -c "from dashboard.utils.data_loader import DataLoader; DataLoader().load_cohort()"

RUN mkdir -p dashboard/cache \
    && useradd --create-home --uid 10001 icuguard \
    && chown -R icuguard:icuguard /app

USER icuguard
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.getenv('PORT','3000')}/healthz\", timeout=3)"

CMD ["python", "app.py"]
