FROM mcr.microsoft.com/devcontainers/python:3.15-trixie

# Runtime dependency for IfcOpenShell geometry engine (OpenMP)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 \
        git \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Pre-install converter dependencies so the container starts fully usable
COPY Server/requirements.txt Server/requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/requirements-dev.txt

# Install Docker CLI so the user can build/run the converter image from inside
# the devcontainer without installing Docker Desktop on the host
RUN curl -fsSL https://get.docker.com | sh
