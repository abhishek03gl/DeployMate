# DeployMate – Setup and Commands Guide

This document contains the commands and instructions required to set up, run, test and maintain DeployMate locally.

## 1. Prerequisites

Install the following software:

| Software | Purpose |
|---|---|
| Python | Backend development |
| Node.js and npm | Frontend development |
| PostgreSQL | Database |
| Git | Version control |
| Windsurf / VS Code | Code editor |

Verify installations:

```powershell
py --version
node --version
npm --version
git --version
```

## 2. Clone the Repository

```powershell
git clone https://github.com/abhishek03gl/DeployMate.git
cd DeployMate
```

## 3. PostgreSQL Setup

Create a PostgreSQL database named:

```text
deploymate_db
```

Configure the database connection in `backend/.env`:

```env
DATABASE_URL=postgresql+pg8000://username:password@localhost:5432/deploymate_db
```

Replace the username and password with your PostgreSQL credentials.

Never commit the actual `.env` file to GitHub.

## 4. Backend Setup

Navigate to the backend:

```powershell
cd backend
```

Create a virtual environment:

```powershell
py -m venv venv
```

Activate the virtual environment:

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then activate the environment again:

```powershell
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
py -m pip install -r requirements.txt
```

Start the backend:

```powershell
py -m uvicorn main:app --reload --port 8000
```

Backend URL:

http://127.0.0.1:8000

Swagger API documentation:

http://127.0.0.1:8000/docs

## 5. Frontend Setup

Open a second terminal.

Navigate to the frontend:

```powershell
cd frontend
```

Install dependencies:

```powershell
npm install
```

Start the development server:

```powershell
npm run dev
```

Frontend URL:

http://localhost:5173

Use the exact URL displayed in the Vite terminal if a different port is selected.

## 6. Running the Complete Application

DeployMate requires both frontend and backend servers to run simultaneously.

### Terminal 1 – Backend

```powershell
cd DeployMate\backend
.\venv\Scripts\Activate.ps1
py -m uvicorn main:app --reload --port 8000
```

### Terminal 2 – Frontend

```powershell
cd DeployMate\frontend
npm run dev
```

Open the frontend in your browser.

## 7. Backend Testing

Navigate to the backend directory:

```powershell
cd backend
```

Run all automated tests:

```powershell
py -m pip install -r requirements-test.txt
py -m pytest -v
```

Run tests with short summary output:

```powershell
py -m pytest -q
```

## 8. Frontend Production Build

Navigate to the frontend directory:

```powershell
cd frontend
```

Install dependencies:

```powershell
npm install
```

Create the production build:

```powershell
npm run build
```

The generated production files are stored in:

```text
frontend/dist/
```

## 9. Git Commands

Check repository status:

```powershell
git status
```

View recent commits:

```powershell
git log --oneline
```

Stage all changes:

```powershell
git add .
```

Commit changes:

```powershell
git commit -m "Update project documentation"
```

Push changes to GitHub:

```powershell
git push origin main
```

Pull the latest changes:

```powershell
git pull origin main
```

## 10. GitHub Actions

Open the repository's Actions page:

https://github.com/abhishek03gl/DeployMate/actions

The CI pipeline automatically runs when changes are pushed to `main` or a pull request targeting `main` is created.

The workflow validates:

- Backend imports.
- Backend automated tests.
- Frontend production build.

## 11. Production URLs

| Component | URL |
|---|---|
| Frontend | https://deploymate-kappa.vercel.app |
| Backend | https://deploymate-api.onrender.com |
| Swagger API Docs | https://deploymate-api.onrender.com/docs |
| GitHub Repository | https://github.com/abhishek03gl/DeployMate |
| GitHub Actions | https://github.com/abhishek03gl/DeployMate/actions |

## 12. Production Environment Variables

### Vercel

Configure:

```env
VITE_API_URL=https://deploymate-api.onrender.com
```

### Render Backend

Configure:

```env
DATABASE_URL=postgresql+pg8000://<database-credentials>
```

Use the actual internal PostgreSQL connection URL supplied by Render, with the `postgresql+pg8000://` driver prefix.

Do not publish database credentials.

Optional GitHub API authentication:

```env
GITHUB_TOKEN=<fine-grained-token-with-read-only-Actions-permission>
```

Set this in Render to raise the GitHub API rate limit for workflow-run syncs.
The backend omits the `Authorization` header when the variable is unavailable,
so local unauthenticated access continues to work. Never commit the actual token;
use `backend/.env.example` as the configuration template.

## 13. Troubleshooting

### Backend does not start

Check whether Python dependencies are installed:

```powershell
py -m pip install -r requirements.txt
```

Verify that `backend/.env` exists and contains a valid database URL.

### Frontend cannot connect to backend

Check:

1. Whether the backend is running.
2. Whether the API URL is correct.
3. Whether CORS allows the frontend origin.
4. Whether the production `VITE_API_URL` is configured correctly.

### PostgreSQL connection error

Check:

1. Whether PostgreSQL is running.
2. Whether the database exists.
3. Whether the username and password are correct.
4. Whether the database URL uses the `postgresql+pg8000://` prefix.

### Frontend build fails

Try:

```powershell
cd frontend
npm install
npm run build
```

### Backend tests fail

Try:

```powershell
cd backend
py -m pip install -r requirements.txt
py -m pytest -v
```

## 14. Important Notes

- Keep the backend and frontend terminals running during local development.
- Do not commit `.env` files.
- Use `.env.example` as the configuration template.
- Production environment variables must be configured in the respective hosting platforms.
- The backend uses PostgreSQL for application persistence.
- Automated tests use an isolated in-memory SQLite database.
- GitHub Actions validates the backend and frontend independently.

---

**DeployMate – Setup, Development and Maintenance Reference**
