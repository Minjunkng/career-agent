FROM python:3.14-slim
WORKDIR /app
COPY requirements.lock .
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY career_agent/ career_agent/
COPY alembic.ini .
COPY migrations/ migrations/
CMD ["python", "-m", "uvicorn", "career_agent.main:app", "--host", "0.0.0.0"]
