# L'image de Lyrathek, pour ordinateurs classiques (amd64) et ARM (arm64).
# Navidrome n'est pas dedans : il a la sienne (voir compose.yaml).
ARG BASE=python:3.13-slim-trixie
FROM ${BASE}

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tini tzdata \
 && rm -rf /var/lib/apt/lists/*

# Mêmes emplacements qu'une installation directe : les scripts sont partagés.
# yt-dlp a son propre compte, seul à pouvoir le mettre à jour.
RUN useradd --system --no-create-home --shell /usr/sbin/nologin lyra-ytdlp \
 && install -d -o lyra-ytdlp /opt/lyra/yt-dlp && install -d /opt/lyra/current
COPY requirements.txt requirements-ytdlp.txt /opt/lyra/current/
RUN python -m venv /opt/lyra/current/venv \
 && /opt/lyra/current/venv/bin/pip install --no-cache-dir --only-binary :all: --disable-pip-version-check \
      -r /opt/lyra/current/requirements.txt \
 && setpriv --reuid lyra-ytdlp --clear-groups env HOME=/tmp sh -ec '\
      python -m venv /opt/lyra/yt-dlp; \
      /opt/lyra/yt-dlp/bin/pip install --no-cache-dir --only-binary :all: --disable-pip-version-check \
        -r /opt/lyra/current/requirements-ytdlp.txt'
COPY . /opt/lyra/current/
RUN /opt/lyra/current/venv/bin/python -m compileall -q /opt/lyra/current/lyra \
 && chmod -R go=rX /opt/lyra/current \
 && ln -s /opt/lyra/current/docker/lyra /usr/local/bin/lyra

ENV PATH=/opt/lyra/yt-dlp/bin:/usr/local/bin:/usr/bin:/bin \
    PYTHONUNBUFFERED=1 XDG_CACHE_HOME=/tmp/cache \
    LYRA_YTDLP=/opt/lyra/yt-dlp/bin/yt-dlp \
    LYRA_CONFIG=/data/lyra.env LYRA_DATA_DIR=/data/lyra LYRA_MUSIC_DIR=/music
WORKDIR /opt/lyra/current
VOLUME ["/data", "/music"]
EXPOSE 8095
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --start-interval=2s \
  CMD ["/bin/bash", "/opt/lyra/current/docker/lyra", "check"]
ENTRYPOINT ["tini", "-g", "--", "/bin/bash", "/opt/lyra/current/docker/entrypoint.sh"]
