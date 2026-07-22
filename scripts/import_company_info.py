import sys
import pandas as pd
from pathlib import Path
from datetime import datetime

from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.database import init_db, get_db_context, Base
from app.db.models import CompanyInfo
from sqlalchemy import text, create_engine
from app.core.config import settings


def setup_logging():
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
    logger.remove()
    logger.add(
        sys.stdout,
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>"
    )


def create_company_info_table():
    logger.info("创建公司信息表...")
    engine = create_engine(
        settings.DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=3600
    )
    Base.metadata.create_all(bind=engine)
    logger.info("表创建完成")


def import_company_info():
    setup_logging()
    init_db()
    
    create_company_info_table()
    
    excel_path = Path(__file__).parent.parent / "正式数据" / "附件1：中药上市公司基本信息（截至到2025年12月22日）.xlsx"
    
    if not excel_path.exists():
        logger.error(f"文件不存在: {excel_path}")
        return
    
    logger.info(f"读取公司信息文件: {excel_path}")
    df = pd.read_excel(excel_path)
    
    logger.info(f"共 {len(df)} 家公司")
    
    with get_db_context() as db:
        for i, row in df.iterrows():
            stock_code = str(row['股票代码']).zfill(6)
            
            existing = db.query(CompanyInfo).filter(
                CompanyInfo.stock_code == stock_code
            ).first()
            
            stock_abbr = row['A股简称'] if pd.notna(row['A股简称']) else None
            company_name = row['公司名称'] if pd.notna(row['公司名称']) else None
            english_name = row['英文名称'] if pd.notna(row['英文名称']) else None
            industry = row['所属证监会行业'] if pd.notna(row['所属证监会行业']) else None
            exchange = row['上市交易所'] if pd.notna(row['上市交易所']) else None
            security_type = row['证券类别'] if pd.notna(row['证券类别']) else None
            region = row['注册区域'] if pd.notna(row['注册区域']) else None
            registered_capital = str(row['注册资本']) if pd.notna(row['注册资本']) else None
            employee_count = int(row['雇员人数']) if pd.notna(row['雇员人数']) else None
            management_count = int(row['管理人员人数']) if pd.notna(row['管理人员人数']) else None
            
            if existing:
                existing.stock_abbr = stock_abbr
                existing.company_name = company_name
                existing.english_name = english_name
                existing.industry = industry
                existing.exchange = exchange
                existing.security_type = security_type
                existing.region = region
                existing.registered_capital = registered_capital
                existing.employee_count = employee_count
                existing.management_count = management_count
                logger.info(f"更新公司: {stock_code} - {stock_abbr}")
            else:
                company = CompanyInfo(
                    serial_number=int(row['序号']),
                    stock_code=stock_code,
                    stock_abbr=stock_abbr,
                    company_name=company_name,
                    english_name=english_name,
                    industry=industry,
                    exchange=exchange,
                    security_type=security_type,
                    region=region,
                    registered_capital=registered_capital,
                    employee_count=employee_count,
                    management_count=management_count
                )
                db.add(company)
                logger.info(f"添加公司: {stock_code} - {stock_abbr}")
        
        db.commit()
    
    with get_db_context() as db:
        count = db.query(CompanyInfo).count()
        logger.info(f"公司信息表共有 {count} 条记录")


def update_stock_abbr_in_tables():
    logger.info("更新其他表中的股票简称...")
    
    with get_db_context() as db:
        result = db.execute(text('''
            UPDATE core_performance_indicators_sheet c
            JOIN company_basic_info ci ON c.stock_code = ci.stock_code
            SET c.stock_abbr = ci.stock_abbr
            WHERE c.stock_abbr IS NULL OR c.stock_abbr = ''
        '''))
        logger.info(f"更新核心业绩指标表: {result.rowcount} 条")
        
        result = db.execute(text('''
            UPDATE balance_sheet b
            JOIN company_basic_info ci ON b.stock_code = ci.stock_code
            SET b.stock_abbr = ci.stock_abbr
            WHERE b.stock_abbr IS NULL OR b.stock_abbr = ''
        '''))
        logger.info(f"更新资产负债表: {result.rowcount} 条")
        
        result = db.execute(text('''
            UPDATE income_sheet i
            JOIN company_basic_info ci ON i.stock_code = ci.stock_code
            SET i.stock_abbr = ci.stock_abbr
            WHERE i.stock_abbr IS NULL OR i.stock_abbr = ''
        '''))
        logger.info(f"更新利润表: {result.rowcount} 条")
        
        result = db.execute(text('''
            UPDATE cash_flow_sheet c
            JOIN company_basic_info ci ON c.stock_code = ci.stock_code
            SET c.stock_abbr = ci.stock_abbr
            WHERE c.stock_abbr IS NULL OR c.stock_abbr = ''
        '''))
        logger.info(f"更新现金流量表: {result.rowcount} 条")
        
        db.commit()


def main():
    logger.info("=" * 60)
    logger.info("导入公司基本信息")
    logger.info("=" * 60)
    
    import_company_info()
    update_stock_abbr_in_tables()
    
    logger.info("=" * 60)
    logger.info("导入完成")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
