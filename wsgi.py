"""
WSGI entry point for local execution and cloud deployment (Azure App Service / Gunicorn).

Local:
    python wsgi.py

Production (Azure App Service / Linux):
    gunicorn --bind=0.0.0.0:8000 --timeout 600 wsgi:app
"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
