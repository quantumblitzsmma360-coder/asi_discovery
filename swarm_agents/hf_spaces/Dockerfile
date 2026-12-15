FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir requests

COPY agent.py /app/agent.py

ENV BRAIN_URL=https://brochures-keywords-diesel-railroad.trycloudflare.com
ENV JOIN_URL=https://adventure-ira-gates-bloom.trycloudflare.com
ENV SWARM_COORDINATOR=https://asi-swarm-coordinator.23m229.workers.dev

CMD ["python", "-u", "/app/agent.py"]
