from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager
from typing import Generator

from app.core.config import settings
from loguru import logger

engine = None
SessionLocal = None
Base = declarative_base()


def init_db():
    global engine, SessionLocal
    
    if engine is None:
        engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            pool_recycle=3600,
            echo=settings.DEBUG
        )
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        logger.info("数据库连接初始化成功")


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        init_db()
    
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context():
    if SessionLocal is None:
        init_db()
    
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session():
    if SessionLocal is None:
        init_db()
    
    return SessionLocal()


def create_tables():
    from app.db.models import (
        CompanyInfo,
        CorePerformanceIndicatorsSheet,
        BalanceSheet,
        IncomeSheet,
        CashFlowSheet
    )
    
    init_db()
    Base.metadata.create_all(bind=engine)
    logger.info("数据库表创建成功")
