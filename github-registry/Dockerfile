FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock /opt/factory/requirements.lock
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r /opt/factory/requirements.lock
RUN useradd --uid 10001 --create-home registry
WORKDIR /app
COPY app.py bootstrap.py registry_files.py lifecycle.py pipeline.py planner.py board_setup.py intake.py /app/
COPY forms/ /app/forms/
USER 10001:10001
EXPOSE 8090
CMD ["python", "/app/app.py"]
