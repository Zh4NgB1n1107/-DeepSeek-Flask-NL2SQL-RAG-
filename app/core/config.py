import os
from typing import Optional
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).parent.parent.parent / ".env")


class Settings:
    def __init__(self):
        self.DB_HOST = os.getenv("DB_HOST", "localhost")
        self.DB_PORT = int(os.getenv("DB_PORT", "3306"))
        self.DB_USER = os.getenv("DB_USER", "root")
        self.DB_PASSWORD = os.getenv("DB_PASSWORD", "121315")
        self.DB_NAME = os.getenv("DB_NAME", "financial_report")
        
        self.DATABASE_URL = f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        self.DEBUG = os.getenv("DEBUG", "false").lower() == "true"
        
        self.DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
        self.DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        
        self.LLM_ENABLED = os.getenv("LLM_ENABLED", "true").lower() == "true"
        self.LLM_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.LLM_REASONER_MODEL = os.getenv("DEEPSEEK_REASONER_MODEL", "deepseek-reasoner")
        
        project_root = Path(__file__).parent.parent.parent
        # ETL默认只处理附件2财务报告，避免误扫附件5研报PDF
        self.PDF_DIRECTORY = Path(
            os.getenv("PDF_DIRECTORY", str(project_root / "正式数据" / "附件2：财务报告"))
        )


settings = Settings()
