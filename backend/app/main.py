from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.models.user import User
from app.routers import auth

Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="IntelliShield API",
    description="Secure Adaptive Authentication Platform",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Device-ID"],
)

app.include_router(auth.router, prefix="/auth")


@app.get("/")
def root():
    return {
        "message": "IntelliShield API is running"
    }
