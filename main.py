from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from database import engine, Base

from routers.router_page import router as router_page
from routers.router_socket import router as router_socket
from routers.router_auth import router as router_auth

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8055",
        "http://localhost:8055",
        "https://ваш-домен.onrender.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = Path(__file__).resolve().parent


@app.on_event("startup")
async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("Таблицы успешно созданы в БД!")


app.include_router(router_page)
app.include_router(router_socket)
app.include_router(router_auth)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
