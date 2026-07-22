import sys
import os
from dotenv import load_dotenv

os.chdir(r'c:\Users\Administrator\Desktop\任务一')
sys.path.insert(0, r'c:\Users\Administrator\Desktop\任务一')

load_dotenv()
print(f"[ENV] API Key loaded: {'sk-...' + os.getenv('DEEPSEEK_API_KEY', '')[-8:] if os.getenv('DEEPSEEK_API_KEY') else 'NOT FOUND'}")

from app.web.app import app
from app.db.database import init_db

print("初始化数据库...")
init_db()

print("=" * 60)
print("财报智能问数助手 Web服务启动")
print("访问地址: http://localhost:5001")
print("=" * 60)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True, threaded=True, use_reloader=False)
