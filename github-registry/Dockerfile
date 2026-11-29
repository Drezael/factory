FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG SOURCE_DATE_EPOCH=1795824000
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --chmod=0644 requirements.lock /opt/factory/requirements.lock
RUN pip install --no-cache-dir --no-compile --require-hashes --only-binary=:all: -r /opt/factory/requirements.lock
RUN groupadd --gid 10001 registry \
    && useradd --uid 10001 --gid 10001 --no-create-home --no-log-init registry \
    && sed -i "s/^registry:!:[0-9]*:/registry:!:20785:/" /etc/shadow
WORKDIR /app
COPY --chmod=0644 app.py bootstrap.py registry_files.py lifecycle.py pipeline.py planner.py board_setup.py intake.py /app/
COPY --chmod=0644 forms/*.yml /app/forms/
USER 10001:10001
EXPOSE 8090
CMD ["python", "/app/app.py"]
