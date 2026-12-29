# Day 16: the recipe for our container
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Install the packages first. Docker reuses this step while requirements.txt stays the same.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only what the agent needs to run.
COPY app/ app/
COPY config/ config/
COPY data/ data/

# Don't run as the admin user inside the container.
RUN useradd --create-home agent
USER agent

EXPOSE 8000
# The host can choose the port with PORT. Without it we use 8000.
CMD ["sh", "-c", "exec uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
