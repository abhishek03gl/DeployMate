# DeployMate – Setup and Commands Guide

This document contains the commands and instructions required to set up, run, test and maintain DeployMate locally.

## 1. Prerequisites

Install the following software:

| Software | Purpose |
|---|---|
| Python | Backend development |
| Node.js 22 and npm | Frontend development |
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

The generated production files are stored in `frontend/dist/`.

## 9. Frontend Connection Recovery Tests

The frontend uses `VITE_API_URL` when set and otherwise targets
`http://127.0.0.1:8000`. Each attempt checks `/api/health` and loads the
dashboard within a shared 15-second deadline. Temporary read failures
retry after 2, 4, 8, and 16 seconds. The maximum is five attempts per cycle,
with a 105-second total retry budget. Existing data stays visible during
recovery. Automatic polling pauses when the cycle fails and resumes after
a successful **Retry Connection**. Requests that change data are sent once.

This handles Render cold starts gracefully. The actual startup delay on
Render remains the same.

Run the frontend recovery tests from the repository root:

```powershell
cd frontend
npm ci
npm test
```

## 10. Git Commands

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

## 11. GitHub Actions

Open the repository's Actions page:

https://github.com/abhishek03gl/DeployMate/actions

The CI pipeline automatically runs when changes are pushed to `main` or a pull request targeting `main` is created.

The workflow validates:

- Backend imports.
- Backend automated tests.
- Frontend automated recovery tests.
- Frontend production build.

## 12. Production URLs

| Component | URL |
|---|---|
| Frontend | https://deploymate-kappa.vercel.app |
| Backend | https://deploymate-api.onrender.com |
| Swagger API Docs | https://deploymate-api.onrender.com/docs |
| GitHub Repository | https://github.com/abhishek03gl/DeployMate |
| GitHub Actions | https://github.com/abhishek03gl/DeployMate/actions |

## 13. Production Environment Variables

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

## 14. Troubleshooting

### Backend does not start

Check whether Python dependencies are installed:

```powershell
py -m pip install -r requirements.txt
```

Verify that `backend/.env` exists and contains a valid database URL.

### Frontend cannot connect to backend

If the banner says **Backend may be waking up**, let the retry cycle run.
If it ends in **Disconnected**, check the following before choosing
**Retry Connection** again:

1. Open `/api/health` on the configured backend URL and confirm it returns JSON.
2. Verify `VITE_API_URL` points to that backend and CORS allows the frontend origin.
3. Check Render logs for startup or database errors if the hosted backend still fails.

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

## 15. Important Notes

- Keep the backend and frontend terminals running during local development.
- Do not commit `.env` files.
- Use `.env.example` as the configuration template.
- Production environment variables must be configured in the respective hosting platforms.
- The backend uses PostgreSQL for application persistence.
- Automated tests use an isolated in-memory SQLite database.
- GitHub Actions validates the backend and frontend independently.

---

**DeployMate – Setup, Development and Maintenance Reference**
