FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src HOME=/tmp
COPY requirements.txt /build/requirements.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check --require-hashes --only-binary=:all: -r /build/requirements.txt
WORKDIR /app/panel
COPY src/bulonator/ /app/src/bulonator/
COPY skills/bulonator/references/ /app/skills/bulonator/references/
COPY panel/bulonator_panel/ /app/panel/bulonator_panel/
RUN chmod -R a+rX /app
USER nobody:nogroup
CMD ["python", "-m", "bulonator_panel.hub"]
