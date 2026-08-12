from fastapi import FastAPI

app = FastAPI(title="CodeGuardian API")

@app.get("/health")
async def health_check():
    return {"status": "healthy"}
