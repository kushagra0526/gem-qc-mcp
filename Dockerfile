# UNTESTED: written 2026-12-18 on a machine where the Docker daemon was not running.
FROM python:3.12-slim AS base
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN useradd --create-home app && mkdir /workspace && chown app /workspace
WORKDIR /workspace

FROM base AS cobra
RUN pip install cobra-mcp==0.1.1
USER app
ENV COBRA_MCP_WORKSPACE_ROOT=/workspace
ENTRYPOINT ["cobra-mcp"]

FROM base AS gem-qc
# Release versions the tools were tested with (Windows, Python 3.12). refineGEMs 2.0.0 is the latest PyPI release.
RUN pip install memote==0.17.0 refineGEMs==2.0.0 cobra==0.32.1 mcp==2.3.0
COPY pyproject.toml README.md /src/
COPY src /src/src
RUN pip install --no-deps /src
USER app
ENV GEM_QC_WORKSPACE=/workspace
ENTRYPOINT ["python", "-m", "gem_qc_mcp.server"]
