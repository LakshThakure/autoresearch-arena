FROM ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7936cc6625ca04cafa6ecc3c2881ddfe90a747c55c74480cd4ac6ffad6a5af1e
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY . /opt/framework
RUN chmod +x /opt/framework/veriloop \
    && ln -sf /opt/framework/veriloop /usr/local/bin/veriloop
RUN uv pip install --system 'scikit-learn==1.7.2' 'pandas==2.3.3' \
    'numpy==2.2.6' 'scipy==1.16.3' 'matplotlib==3.10.7'
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 VERILOOP_REPO=/opt/framework
