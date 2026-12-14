# TaskFlow - Project Instructions

## Stack- Frontend: React + TypeScript + Tailwind- Backend: Python + FastAPI- Database: PostgreSQL + SQLAlchemy + Alembic- Tests: Pytest + Playwright

## Business rules- Users must log in. Passwords are hashed.- A project belongs to an organization and needs a name.- A task has: title, description, status, priority, due date, project ID, 
optional assignee.- Task status: TODO, IN_PROGRESS, COMPLETED

## Code rules- Frontend: reusable components, TypeScript types, loading/empty/error 
states.- Backend: FastAPI routers, Pydantic validation, logic outside route 
handlers.- Database: Alembic migrations, foreign keys, no credentials in code.
## Security and tests- Never hardcode secrets. Validate all input.- Users can't see other organizations' data.- Write pytest tests for APIs, Playwright for the UI.