FROM python:3.11-slim

# Install system dependencies for comprehensive build and test execution
RUN apt-get update && apt-get install -y \
    git \
    curl \
    build-essential \
    python3-dev \
    nodejs \
    npm \
    openjdk-17-jdk \
    maven \
    gradle \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js tools globally
RUN npm install -g typescript eslint prettier nyc playwright

# Install Python tools
RUN pip install --no-cache-dir \
    mypy \
    pyright \
    black \
    isort \
    flake8 \
    pylint \
    pytest \
    pytest-cov \
    pytest-xdist \
    coverage \
    faker \
    hypothesis \
    psutil \
    memory-profiler

WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY main.py .

# Create non-root user
RUN useradd --create-home --shell /bin/bash builder
RUN chown -R builder:builder /app
USER builder

EXPOSE 8006

CMD ["python", "main.py"]
