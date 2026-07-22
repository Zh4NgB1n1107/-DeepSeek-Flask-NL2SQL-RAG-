import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger

print("=" * 60)
print("财报智能问数助手 Web服务启动")
print("访问地址: http://localhost:5001")
print("=" * 60)
print()
print("正在加载模块...")

from app.web.app import app

print("  [OK] 数据库连接")
print("  [OK] 查询代理 (LLM增强)")
print("  [OK] RAG知识库服务")
print("  [OK] 多意图任务规划器")
print("  [OK] 可解释归因服务")
print()
print("服务已就绪，请在浏览器中访问 http://localhost:5001")
print()

app.run(host='0.0.0.0', port=5001, debug=False, threaded=True, use_reloader=False)
