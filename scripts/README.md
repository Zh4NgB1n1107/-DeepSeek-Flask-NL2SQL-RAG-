# Scripts Guide

本目录脚本按“比赛交付”优先级分为三类：**必需**、**建议保留**、**可归档/可删除**。  
如果你只关心最终提交，先看“必需脚本”。

## 必需脚本（建议保留）

### 1) `run_submission.py`
- 作用：一键生成任务二、任务三提交文件。
- 输出：
  - `result/result_2.xlsx`
  - `result/result_3.xlsx`
- 用法：
```bash
python scripts/run_submission.py
python scripts/run_submission.py --limit2 5 --limit3 5
```

### 2) `process_task2_questions.py`
- 作用：处理附件4问题，按附件7表3格式生成 `result_2.xlsx`。
- 关键特性：
  - 回答字段按附件7表2 JSON结构。
  - 图表统一复制到 `result/`，命名为 `问题编号_顺序编号.jpg`，如 `B1002_1.jpg`。
- 用法：
```bash
python scripts/process_task2_questions.py
python scripts/process_task2_questions.py --limit 10
python scripts/process_task2_questions.py --input "正式数据/附件4：问题汇总.xlsx" --output "result/result_2.xlsx"
```

### 3) `process_task3_questions.py`
- 作用：处理附件6问题，按附件7表6格式生成 `result_3.xlsx`。
- 关键特性：
  - 回答字段按附件7表5 JSON结构（含可选 `references`）。
  - 图表统一复制到 `result/`，命名为 `问题编号_顺序编号.jpg`。
- 用法：
```bash
python scripts/process_task3_questions.py
python scripts/process_task3_questions.py --limit 10
python scripts/process_task3_questions.py --input "正式数据/附件6：问题汇总.xlsx" --output "result/result_3.xlsx"
```

## 建议保留（数据构建与验证）

### `run_llm_etl.py`
- 作用：从附件2财报PDF抽取结构化数据入库（任务一核心脚本）。
- 用法：
```bash
python scripts/run_llm_etl.py --limit 20 --dry-run
python scripts/run_llm_etl.py
```

### `build_knowledge_base.py`
- 作用：构建附件5研报知识库（任务三增强依赖）。
- 用法：
```bash
python scripts/build_knowledge_base.py
```

### `run_attachment_regression.py`
- 作用：按附件4/6跑回归并输出报告（JSON+Markdown）。
- 用法：
```bash
python scripts/run_attachment_regression.py --attachment 4 --limit 20
python scripts/run_attachment_regression.py --attachment 6 --limit 20
```

### `init_db.py`
- 作用：初始化数据库表结构。
- 用法：
```bash
python scripts/init_db.py
```

### `import_company_info.py`
- 作用：导入附件1公司基础信息并补全各财务表股票简称。
- 用法：
```bash
python scripts/import_company_info.py
```

## 推荐最小工作流（正式跑）

1. 初始化与导入基础信息
```bash
python scripts/init_db.py
python scripts/import_company_info.py
```

2. ETL与知识库（若数据库未完成）
```bash
python scripts/run_llm_etl.py
python scripts/build_knowledge_base.py
```

3. 生成提交文件
```bash
python scripts/run_submission.py
```

4. 回归抽检
```bash
python scripts/run_attachment_regression.py --attachment 4 --limit 20
python scripts/run_attachment_regression.py --attachment 6 --limit 20
```

## 注意事项

- 运行前确保 MySQL 可连接（你之前出现过 `WinError 10061`）。
- `.env` 中数据库与 API 参数需正确配置。
- 交付规范要求图表在 `result/` 且命名 `问题编号_顺序编号.jpg`；当前 `process_task2_questions.py` / `process_task3_questions.py` 已按此执行。

