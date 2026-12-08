# Web App Local Run & Cloud Deployment Guide (Step #2)

## Running Locally

1. Activate the virtual environment and install dependencies:
   ```powershell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **If connecting to Azure SQL Database from Windows:**
   - Install **Microsoft ODBC Driver 18 for SQL Server** (Windows x64 MSI from Microsoft Learn).
   - In the Azure Portal → your SQL Server → **Networking**, add your current IP address to the firewall rules.
   - Ensure `.env` contains your real `DATABASE_URL` and a strong `SECRET_KEY`.
3. Start the web server:
   ```powershell
   python wsgi.py
   ```
   Then open http://127.0.0.1:5000 in your browser, click **Create one** to register (Username, Email, Password), and sign in.

## Deploying to Azure App Service (Linux Python)

1. **Create Web App in Azure Portal:**
   - **Publish:** Code
   - **Runtime stack:** Python 3.11 or 3.12
   - **Operating System:** Linux
   - **Pricing plan:** Free (F1) or Basic (B1)
2. **Connect GitHub repository:**
   - Go to **Deployment Center** → choose **GitHub**, select this repo and branch (`main`), and save.
3. **Configure Environment Variables** (**Settings → Environment variables → App settings**):
   - `DATABASE_URL` = your full `mssql+pyodbc://...` (or `postgresql+psycopg2://...`) connection string
   - `SECRET_KEY` = a random secret string (e.g., generated via `python -c "import secrets; print(secrets.token_hex(32))"`)
   - `SCM_DO_BUILD_DURING_DEPLOYMENT` = `true`
4. **Configure Startup Command** (**Settings → Configuration → General settings → Startup Command**):
   ```bash
   gunicorn --bind=0.0.0.0:8000 --timeout 600 wsgi:app
   ```
   *(Azure App Service Linux Python images include ODBC Driver 18 for SQL Server out of the box.)*
5. **Allow Azure App Service to reach Azure SQL:**
   - In Azure Portal → your Azure SQL Server → **Networking** → check **"Allow Azure services and resources to access this server"** and save.
6. **Verify live deployment:**
   - Visit `https://<your-app-name>.azurewebsites.net/health` → should return `{"status": "ok"}`.
   - Visit `https://<your-app-name>.azurewebsites.net/` → should redirect to `/login` showing Username, Email, and Password.
   - Add the live URL to `README.md`.
