FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir urllib3 requests

COPY agent.py /app/agent.py

ENV SWARM_BRAIN=https://gray-spare-discussion-cad.trycloudflare.com
ENV SWARM_JOIN=https://memory-ethnic-draws-isbn.trycloudflare.com
ENV SWARM_CAPS=reasoning,coding,research
ENV SWARM_AGENT_ID=hf-space-agent

EXPOSE 7860

CMD ["python", "agent.py"]
