# database.py
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase

# ВАЖНО: замените "password" на ваш пароль от PostgreSQL (пользователь postgres)
DATABASE_URL = "postgresql+asyncpg://postgres:123@localhost:5432/postgres"

# Создаем асинхронный движок
engine = create_async_engine(DATABASE_URL, echo=False)

# Создаем фабрику сессий (через нее мы будем делать запросы к БД)
async_session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# Базовый класс для всех наших моделей (таблиц)
class Base(DeclarativeBase):
    pass

# Зависимость для FastAPI (чтобы получать сессию БД в эндпоинтах)
async def get_db():
    async with async_session_maker() as session:
        yield session