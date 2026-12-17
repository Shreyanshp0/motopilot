# Development Guide

## Running Tests

Run the `unittest` suite (works with system Python 3.11+ without extra packages; API tests skip cleanly if `fastapi`/`pydantic` are absent):

```bash
cd /home/shreyanshp0/Projects/motopilot
python3 -m unittest discover -s tests -v
```

With `.venv` and dev dependencies installed:

```bash
pytest -v
ruff check laptop mobile integrations tests
mypy laptop mobile integrations
```

## Running the Fedora Agent (once `fastapi` and `uvicorn` are installed)

```bash
export MOTOPILOT_API_TOKEN="your-local-secret-token"
uvicorn laptop.api.app:create_app --factory --host 127.0.0.1 --port 8766
```

# 1. Create the virtual environment (only needed once)
python3 -m venv .venv

# 2. Activate it
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements-dev.txt