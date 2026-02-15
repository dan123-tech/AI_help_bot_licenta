# ═══════════════════════════════════════════════════════
# FleetStream Universal Help-Bot - Docker Image
# ═══════════════════════════════════════════════════════
FROM python:3.12-slim

# Set labels
LABEL maintainer="FleetStream Team"
LABEL description="Universal Help-Bot powered by Gemini 1.5 Flash"

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create non-root user
RUN useradd -m -r helpbot && chown -R helpbot:helpbot /app
USER helpbot

# Expose port
EXPOSE 8501

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8501/health || exit 1

# Start the application
CMD ["python", "main.py"]
