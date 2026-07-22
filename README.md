# 上市公司财报智能问数助手

基于大语言模型的上市公司财务报告智能问答系统，支持自然语言查询、NL2SQL、RAG 检索增强、归因分析与可视化。

## 技术栈

| 分类 | 技术 |
|------|------|
| **Web 框架** | Flask + Flask-CORS |
| **LLM** | DeepSeek API（OpenAI 兼容） |
| **AI 框架** | LangChain、LangGraph、Sentence-Transformers |
| **数据库** | MySQL + SQLAlchemy ORM |
| **向量存储** | Chroma |
| **数据处理** | pandas、numpy、PyPDF2 |
| **可视化** | matplotlib、seaborn |
| **日志** | loguru |

## 功能

- 自然语言查询上市公司财务数据（NL2SQL）
  - 意图识别（单指标查询 / 对比分析 / 归因分析）
  - 槽位提取（公司、指标、时间区间）
  - SQL 自动生成与交叉验证
- 财务报告 RAG 检索增强回答
- 归因分析（指标变动原因）
- 图表生成（趋势图、排名图、现金流分析）
- 多轮对话

## 架构

```
app/
  app.py               # Flask 主入口
  agents/
    query_agent.py      # 智能查询 Agent
  db/
    database.py          # 数据库连接
    models.py            # SQLAlchemy 数据模型
  services/
    nl2sql/              # 自然语言转 SQL
    rag/                 # 检索增强生成
    llm/                 # LLM ETL 处理
    answer/              # 回答生成
    attribution/         # 归因分析
    planning/            # 任务规划与执行
    validation/          # 跨表交叉验证
    visualization/       # 图表生成
    intent/              # 意图分类
  web/                   # 前端界面
  scripts/               # 数据处理脚本
  config/                # 公司信息配置
```

## 快速开始

```bash
# 安装依赖
pip install flask flask-cors langchain langchain-openai langchain-chroma \
    langgraph sqlalchemy pymysql pandas numpy matplotlib seaborn \
    sentence-transformers pypdf2 loguru

# 配置环境变量
cp .env.example .env
# 编辑 .env，填入 DeepSeek API Key 和 MySQL 连接信息

# 初始化数据库
python scripts/init_db.py

# 启动
python run_web.py
```
