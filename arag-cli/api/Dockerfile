FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl && \
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y && \
    rm -rf /var/lib/apt/lists/*
ENV PATH="/root/.cargo/bin:${PATH}"

WORKDIR /build
COPY Cargo.toml Cargo.lock /build/
COPY src/ /build/src/
COPY index/ /build/index/
RUN cargo build --release && \
    cp /build/target/release/arag-cli /usr/local/bin/ && \
    cargo clean && \
    rm -rf /root/.rustup /root/.cargo/registry

WORKDIR /app
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ /app/
ENV PYTHONPATH=/app

EXPOSE 8080
COPY api/start.sh /start.sh
RUN chmod +x /start.sh
CMD ["/start.sh"]