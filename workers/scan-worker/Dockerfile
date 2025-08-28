FROM python:3.11-slim

# Install system dependencies for language analysis and security scanning
RUN apt-get update && apt-get install -y \
    git \
    curl \
    build-essential \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY main.py .

# Create non-root user
RUN useradd --create-home --shell /bin/bash scanner
RUN chown -R scanner:scanner /app
USER scanner

EXPOSE 8004

CMD ["python", "main.py"]
