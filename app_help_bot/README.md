# FleetStream Universal Help-Bot

An AI-powered assistant that indexes the **entire FleetStream codebase**, answers questions, debugs errors, and monitors services. Powered by **Gemini 1.5 Flash** with its 1M token context window.

## Architecture

```
+-------------------+       +-------------------+       +-------------------+
|                   |       |                   |       |                   |
|  Help-Bot (8501)  | <---> | FleetStream App   | <---> |  PostgreSQL DB    |
|  Python/FastAPI   |  DNS  |  Next.js (3000)   |       |  (5432)           |
|  Gemini 1.5 Flash |       |                   |       |                   |
+-------------------+       +-------------------+       +-------------------+
        |
        |  Reads at startup
        v
+-------------------+
|  FleetStream      |
|  Source Code      |
|  /docs, /src,     |
|  /prisma, etc.    |
+-------------------+
```

## Features

| Feature | Description |
|---------|-------------|
| **AI Chat** | Ask anything about the codebase - Gemini has read ALL files |
| **Error Debug** | Paste an error, get the exact file/line and fix |
| **Code Search** | Search across all indexed files and functions |
| **Service Monitor** | Check health of all Docker services |
| **Inter-App Router** | Trigger actions in other services via Docker DNS |
| **Auto Re-Index** | Picks up code changes every 5 minutes |
| **Modern Web UI** | Dark-themed chat interface with markdown support |

## Quick Start

### Option 1: Run Locally (Development)

```bash
# 1. Navigate to the bot directory
cd app_help_bot

# 2. Create a virtual environment
python -m venv venv
venv\Scripts\activate      # Windows
# source venv/bin/activate  # Linux/Mac

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment (edit .env with your values)
#    GEMINI_API_KEY is already set
#    CODEBASE_PATH points to your FleetStream project

# 5. Run the bot
python main.py
```

Open **http://localhost:8501** in your browser.

### Option 2: Run with Docker (Standalone)

```bash
cd app_help_bot

# Build and run (reads .env for GEMINI_API_KEY)
docker compose up --build
```

### Option 3: Run with Full Stack (Integration)

This runs the Help Bot alongside the main FleetStream app, all connected via Docker internal DNS.

```bash
cd app_help_bot

# Set your Gemini API key
# (already in .env or pass as environment variable)

# Run everything
docker compose -f docker-compose.integration.yml up --build
```

Services available:
- **FleetStream App**: http://localhost:3000
- **Help Bot UI**: http://localhost:8501
- **PostgreSQL**: localhost:5432

## API Endpoints

### Chat
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/chat/message` | Send a chat message |
| POST | `/api/chat/explain` | Explain a service/module |
| DELETE | `/api/chat/session/{id}` | Clear a chat session |

### Error Search
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/search/error` | Search for an error + AI analysis |
| POST | `/api/search/code` | Search code files |
| GET | `/api/search/file/{path}` | Get file content |
| GET | `/api/search/structure` | Get project structure tree |

### Service Actions
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/actions/services` | List all services |
| GET | `/api/actions/services/{id}/health` | Check service health |
| GET | `/api/actions/health/all` | Check all services |
| POST | `/api/actions/execute` | Execute a service action |
| POST | `/api/actions/proxy` | Proxy request to a service |

### System
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| GET | `/api/status` | Full system status |
| POST | `/api/reindex` | Trigger codebase reindex |

## How "Fine-Tuning" Works

Since Gemini 1.5 Flash doesn't support traditional fine-tuning, we achieve equivalent results through **context engineering**:

1. **Full Codebase Injection**: At startup, the bot indexes every file in the FleetStream project and feeds it into Gemini's 1M token context window.

2. **Domain Knowledge Base**: Pre-built knowledge about FleetStream's architecture, common errors, and fixes is injected as structured context (`core/knowledge_base.py`).

3. **Few-Shot Examples**: Real conversation examples teach Gemini the expected response format.

4. **Error Pattern Database**: Known error patterns with causes and fixes are maintained for instant responses.

5. **Live Code Search**: When debugging, the bot first searches the actual code, then sends those results to Gemini for analysis.

This approach means Gemini responds as if it was trained specifically on FleetStream.

## Project Structure

```
app_help_bot/
├── main.py                          # FastAPI application entry point
├── config.py                        # Settings and configuration
├── requirements.txt                 # Python dependencies
├── .env                             # Environment variables (API keys)
├── .gitignore                       # Git ignore rules
├── Dockerfile                       # Docker image definition
├── docker-compose.yml               # Standalone Docker setup
├── docker-compose.integration.yml   # Full stack with FleetStream
├── core/
│   ├── indexer.py                   # Codebase indexer (reads all files)
│   ├── gemini_client.py             # Gemini 1.5 Flash integration
│   ├── error_search.py              # Error search engine
│   ├── service_router.py            # Inter-service communication
│   └── knowledge_base.py            # Pre-built domain knowledge
├── routers/
│   ├── chat.py                      # Chat API endpoints
│   ├── search.py                    # Search API endpoints
│   ├── health.py                    # Health & status endpoints
│   └── actions.py                   # Service action endpoints
├── templates/
│   └── index.html                   # Web UI template
├── static/
│   ├── css/style.css                # UI styles
│   └── js/app.js                    # Frontend JavaScript
└── README.md                        # This file
```

## Docker Network Communication

When running with `docker-compose.integration.yml`, all services are on the `fleetstream-network` bridge network and can communicate using Docker DNS names:

```
fleetstream-helpbot  -->  fleetstream-app:3000     (API calls)
fleetstream-helpbot  -->  fleetstream-db:5432      (health checks)
fleetstream-helpbot  -->  fleetstream-sqlserver:1433 (if running)
fleetstream-helpbot  -->  ai-verification:8080     (if running)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `GEMINI_API_KEY` | (required) | Google Gemini API key |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Gemini model to use |
| `CODEBASE_PATH` | `/codebase` | Path to FleetStream source (Docker: mount point) |
| `MAIN_APP_URL` | `http://fleetstream-app:3000` | Main app URL (Docker DNS) |
| `MAIN_DB_HOST` | `fleetstream-db` | PostgreSQL host (Docker DNS) |
| `BOT_PORT` | `8501` | Help bot port |
| `INDEX_REFRESH_INTERVAL` | `300` | Re-index interval in seconds |
| `MAX_INDEX_FILES` | `500` | Maximum files to index |
