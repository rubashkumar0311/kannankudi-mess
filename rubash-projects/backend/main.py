from fastapi import FastAPI

app = FastAPI(
    title="TaskFlow API",
    description="TaskFlow - Project Management API",
    version="0.1.0"
)

@app.get("/")
async def root():
    {"message": "Welcome to TaskFlow API"}