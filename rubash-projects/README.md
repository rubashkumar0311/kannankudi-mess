# TaskFlow - Rubash Projects

## Overview
TaskFlow is a task management application built with a modern full-stack approach.

## Stack
- **Frontend**: React + TypeScript + Tailwind CSS
- **Backend**: Python + FastAPI
- **Database**: PostgreSQL + SQLAlchemy + Alembic
- **Tests**: Pytest + Playwright

## Project Structure
```
rubash-projects/
├── frontend/           # React + TypeScript + Tailwind
│   ├── src/            # Source files
│   ├── public/         # Public assets
│   ├── package.json    # Dependencies and scripts
│   ├── tailwind.config.js  # Tailwind configuration
│   ├── postcss.config.js   # PostCSS configuration
│   └── vite.config.ts      # Vite configuration
├── backend/            # Python + FastAPI
│   ├── app/            # Application source
│   ├── main.py         # FastAPI entry point
│   ├── requirements.txt  # Python dependencies
│   └── .env.example    # Environment variables example
├── alembic/            # Database migrations
│   └── versions/       # Migration files
├── tests/              # Test suites
│   ├── api/            # Pytest tests for APIs
│   └── ui/             # Playwright tests for UI
└── README.md           # Project documentation
```

## Development
### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Backend
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

### Database
```bash
cd backend
alembic init alembic  # Already initialized
alembic migrate -m "initial migration"
alembic upgrade head
```

### Tests
```bash
# Pytest API tests
cd tests/api
pytest

# Playwright UI tests
cd tests/ui
npx playwright test
```