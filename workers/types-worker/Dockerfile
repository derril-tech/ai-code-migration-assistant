FROM python:3.11-slim

# Install system dependencies for type analysis and test generation
RUN apt-get update && apt-get install -y \
    git \
    curl \
    build-essential \
    python3-dev \
    nodejs \
    npm \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js tools globally
RUN npm install -g typescript eslint

WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY main.py .

# Create non-root user
RUN useradd --create-home --shell /bin/bash typer
RUN chown -R typer:typer /app
USER typer

EXPOSE 8007

CMD ["python", "main.py"]
