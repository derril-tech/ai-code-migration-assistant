FROM python:3.11-slim

# Install system dependencies for graph analysis and visualization
RUN apt-get update && apt-get install -y \
    git \
    curl \
    build-essential \
    graphviz \
    graphviz-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY main.py .

# Create non-root user
RUN useradd --create-home --shell /bin/bash grapher
RUN chown -R grapher:grapher /app
USER grapher

EXPOSE 8005

CMD ["python", "main.py"]
