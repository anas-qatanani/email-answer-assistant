FROM python:3.12-slim
WORKDIR /app
COPY . .
# The models run in Ollama on the host; the container holds only code and documents.
ENV LLM_BASE_URL=http://host.docker.internal:11434/v1 RUNS_DB=/data/runs.db HOST=0.0.0.0
RUN useradd --create-home app && mkdir /data && chown -R app /data /app/results
USER app
VOLUME /data
EXPOSE 9105
CMD ["python", "metrics.py"]
