FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.lock .
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY career_agent/ career_agent/
COPY alembic.ini .
COPY migrations/ migrations/
USER 10001:10001
CMD ["python", "-m", "uvicorn", "career_agent.main:app", "--host", "0.0.0.0"]
