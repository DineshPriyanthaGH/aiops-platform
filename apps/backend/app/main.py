from fastapi import FastAPI

app = FastAPI(
    title="AIOps Platform API",
    description="Intelligent Cloud Operations and Automated Incident Management Platform",
    version="1.0.0"
)


@app.get("/")
async def root():
    return {
        "message": "Welcome to AIOps Platform",
        "status": "running",
        "version": "1.0.0"
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "AIOps Backend"
    }