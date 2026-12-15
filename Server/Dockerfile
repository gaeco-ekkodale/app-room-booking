# Pinned to the patch release; raise it deliberately (security releases of Python and Debian).
FROM python:3.15.3-slim-trixie

WORKDIR /app

# ifcopenshell's wheel links against libgomp (OpenMP) for its geometry kernel.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chmod +x /app/entrypoint.sh \
    && useradd --system --create-home --uid 10001 roombooking

ENV PORT=80
ENV LOG_LEVEL=info

# Not root. Port 80 still binds: Docker lets every user of a container bind low ports
# (net.ipv4.ip_unprivileged_port_start=0, Docker 20.10 and later).
USER roombooking

EXPOSE 80

ENTRYPOINT ["/app/entrypoint.sh"]
