import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.db.database import create_tables

if __name__ == '__main__':
    print("初始化数据库表...")
    create_tables()
    print("数据库表初始化完成")
