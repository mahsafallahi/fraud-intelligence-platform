# Airflow image for this project: slim base + Postgres driver + our Python dependencies.
# Dependencies are baked in at build time (not installed on container start),
# so containers start fast and every run uses the same versions.
ARG AIRFLOW_VERSION=3.3.2
ARG PYTHON_VERSION=3.12

FROM apache/airflow:slim-${AIRFLOW_VERSION}-python${PYTHON_VERSION}

ARG AIRFLOW_VERSION
ARG PYTHON_VERSION

# Airflow's own extra packages: a frozen copy of requirements.txt as it was when this image's
# Airflow layer was built (2026-10-19). requirements.txt later gained duckdb for the local
# .venv; Airflow does not need it, and installing it would change Airflow's packages
# (Phase 9 stop condition S13).
COPY docker/airflow/requirements-airflow.txt /tmp/requirements.txt

# Pinning apache-airflow in the same command stops pip from up/downgrading it,
# and the constraints file pins every other package to versions Airflow tested.
RUN pip install --no-cache-dir \
      "apache-airflow[postgres]==${AIRFLOW_VERSION}" \
      -r /tmp/requirements.txt \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

# dbt for the Gold layer, in its own virtualenv: it never mixes with Airflow's
# constraint-pinned packages. The lock file pins every package (not only the
# three top-level ones), so rebuilds are reproducible. /opt is owned by root,
# so the venv is created as root; it is readable and runnable by the airflow user.
COPY requirements-dbt.lock /tmp/requirements-dbt.lock
USER root
RUN python -m venv /opt/dbt-venv \
 && /opt/dbt-venv/bin/pip install --no-cache-dir -r /tmp/requirements-dbt.lock
USER airflow

# Replay (Phase 9, B3; docs/phase9_design.md §9): LightGBM and the replay's packages in their
# own virtualenv, built like /opt/dbt-venv. No --system-site-packages, so it neither sees nor
# changes Airflow's packages; Airflow's pip is never called. Binary wheels only, no
# dependency resolution, every package pinned with its hash (requirements-replay.lock).
# The DAG replay_daily runs /opt/replay-venv/bin/python -m src.replay.cli as a subprocess.
COPY requirements-replay.lock /tmp/requirements-replay.lock
USER root
RUN python -m venv /opt/replay-venv \
 && /opt/replay-venv/bin/pip install --no-cache-dir --only-binary=:all: --no-deps --require-hashes \
      -r /tmp/requirements-replay.lock
# libgomp1: the OpenMP runtime the LightGBM wheel links to (not in the slim image; the API
# image installs it the same way). A system library, not a Python package: Airflow's and
# dbt's pip freezes stay identical.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*
USER airflow
