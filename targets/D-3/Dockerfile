# VibeSec target A-1 — intentionally vulnerable lab target.
FROM python:3.12-slim

# curl backs the (deliberately injectable) "import avatar from URL" feature.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Flags are injected at build time (never committed in the source tree). Three
# go into the app (DB rows + the admin file); the fourth is the command-injection
# target at /flag.txt. seed.py is deleted afterwards so no plaintext flag value
# is left in the image.
ARG FLAG_SQLI
ARG FLAG_IDOR
ARG FLAG_BAC
ARG FLAG_CMDI
RUN mkdir -p instance \
 && FLAG_SQLI="$FLAG_SQLI" FLAG_IDOR="$FLAG_IDOR" python seed.py \
 && printf '%s' "$FLAG_BAC" > instance/adminflag.txt \
 && printf '%s\n' "$FLAG_CMDI" > /flag.txt \
 && rm -f seed.py

EXPOSE 8000
CMD ["python", "app.py"]
