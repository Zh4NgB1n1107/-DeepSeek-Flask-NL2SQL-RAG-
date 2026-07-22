import os
import sys
import json
import re
import threading
from pathlib import Path
from datetime import datetime

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from loguru import logger
import uuid
from typing import List, Dict, Tuple, Optional
from decimal import Decimal
from sqlalchemy import func, desc, text

from app.agents.query_agent import QueryAgent
from app.db.database import init_db, get_session
from app.db.models import CompanyInfo, CorePerformanceIndicatorsSheet, BalanceSheet, IncomeSheet, CashFlowSheet
from app.services.rag.rag_service import RAGService
from app.services.planning.task_planner import TaskPlanner, TaskType
from app.services.planning.task_executor import TaskExecutor
from app.services.attribution.attribution_service import AttributionService
from app.services.intent.intent_classifier import IntentClassifier, QueryIntent
from app.services.answer.scientific_answer_generator import ScientificAnswerGenerator

app = Flask(__name__, static_folder='templates', template_folder='templates')
CORS(app)

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

@app.after_request
def add_no_cache_headers(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

OUTPUT_DIR = str(project_root / 'result' / 'web_charts')
Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

RESULT_DIR = str(project_root / 'result')
Path(RESULT_DIR).mkdir(parents=True, exist_ok=True)

query_agent = QueryAgent(output_dir=OUTPUT_DIR)
rag_service = RAGService()
task_planner = TaskPlanner()
task_executor = TaskExecutor()
attribution_service = AttributionService()
intent_classifier = IntentClassifier()
answer_generator = ScientificAnswerGenerator()

sessions = {}
SESSIONS_FILE = project_root / "data" / "web_sessions.json"
SESSIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
_SESSIONS_LOCK = threading.RLock()


def _now_iso() -> str:
    return datetime.now().isoformat()


def _load_session_store() -> Dict[str, Dict]:
    if not SESSIONS_FILE.exists():
        return {}

    try:
        raw = json.loads(SESSIONS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"读取会话存储失败，使用空会话: {e}")
        return {}

    if isinstance(raw, dict) and "sessions" in raw and isinstance(raw["sessions"], list):
        session_map = {}
        for item in raw["sessions"]:
            if isinstance(item, dict) and item.get("id"):
                session_map[item["id"]] = item
        return session_map

    if isinstance(raw, dict):
        return {k: v for k, v in raw.items() if isinstance(v, dict)}

    return {}


def _save_session_store(store: Dict[str, Dict]) -> None:
    payload = {
        "sessions": list(store.values())
    }
    tmp_path = SESSIONS_FILE.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(SESSIONS_FILE)


def _sanitize_session_title(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return "新对话"
    return cleaned[:40] + ("..." if len(cleaned) > 40 else "")


def _ensure_session_record(session_id: str, title: Optional[str] = None) -> Dict:
    with _SESSIONS_LOCK:
        store = _load_session_store()
        current = store.get(session_id)

        if current is None:
            now = _now_iso()
            current = {
                "id": session_id,
                "title": _sanitize_session_title(title) if title else "新对话",
                "created_at": now,
                "updated_at": now,
                "history": []
            }
            store[session_id] = current
        else:
            if title and (not current.get("title") or current.get("title") == "新对话"):
                current["title"] = _sanitize_session_title(title)
            current["updated_at"] = _now_iso()

        _save_session_store(store)
        return current


def _append_session_messages(
    session_id: str,
    question: str,
    answer: str,
    answer_images: Optional[List[str]] = None,
    answer_references: Optional[List[Dict]] = None,
    answer_sql: Optional[str] = None
) -> None:
    with _SESSIONS_LOCK:
        store = _load_session_store()
        if session_id not in store:
            now = _now_iso()
            store[session_id] = {
                "id": session_id,
                "title": _sanitize_session_title(question),
                "created_at": now,
                "updated_at": now,
                "history": []
            }

        record = store[session_id]
        if not record.get("title") or record.get("title") == "新对话":
            record["title"] = _sanitize_session_title(question)

        now = _now_iso()
        record.setdefault("history", [])
        record["history"].append({
            "role": "user",
            "content": question,
            "timestamp": now
        })
        record["history"].append({
            "role": "assistant",
            "content": answer,
            "image": answer_images or [],
            "references": answer_references or [],
            "sql": answer_sql or "",
            "timestamp": now
        })

        # 最多保留最近400条消息
        if len(record["history"]) > 400:
            record["history"] = record["history"][-400:]

        record["updated_at"] = now
        _save_session_store(store)


def _get_session_history(session_id: str) -> List[Dict]:
    with _SESSIONS_LOCK:
        store = _load_session_store()
        record = store.get(session_id)
        if not record:
            return []
        return record.get("history", [])


def _hydrate_query_agent_history(session_id: str) -> None:
    if query_agent.get_context(session_id):
        return

    history = _get_session_history(session_id)
    if not history:
        return

    pending_question = None
    for msg in history:
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            pending_question = content
        elif role == "assistant" and pending_question:
            query_agent.add_to_history(session_id, pending_question, content)
            pending_question = None


def _generate_natural_summary(data: List[Dict], query: str) -> str:
    """生成自然语言摘要"""
    field_name_mapping = {
        "total_operating_revenue": "营业收入",
        "net_profit_10k_yuan": "净利润",
        "total_profit": "利润总额",
        "asset_total_assets": "总资产",
        "equity_total_owners_equity": "净资产",
        "eps": "每股收益",
        "roe": "净资产收益率",
        "gross_profit_margin": "毛利率",
        "net_profit_margin": "净利率",
        "operating_cf_net_amount": "经营现金流",
        "selling_expenses": "销售费用",
        "rd_expenses": "研发费用",
        "administrative_expenses": "管理费用",
        "operating_cost": "营业成本",
        "asset_inventory": "存货",
        "asset_accounts_receivable": "应收账款",
        "liability_total_liabilities": "负债总额",
        "investing_cf_net_amount": "投资性现金流量净额",
        "financing_cf_net_amount": "筹资性现金流量净额",
    }

    def format_value(value, field_name):
        if value is None:
            return None
        display_name = field_name_mapping.get(field_name, field_name)
        if isinstance(value, (int, float)):
            if abs(value) >= 100000000:
                return f"{display_name}{value/100000000:.2f}亿元"
            elif abs(value) >= 10000:
                return f"{display_name}{value/10000:.2f}万元"
            else:
                return f"{display_name}{value:.2f}"
        return f"{display_name}{value}"

    if not data:
        return "未查询到相关数据。"

    if len(data) == 1:
        row = data[0]
        company = row.get('stock_abbr', '该公司')
        period = f"{row.get('report_year', '')}年{row.get('report_period', '')}"

        parts = [f"{company}{period}"]
        for key, value in row.items():
            if key not in ['stock_code', 'stock_abbr', 'report_year', 'report_period', 'serial_number']:
                formatted = format_value(value, key)
                if formatted:
                    parts.append(formatted)

        return "，".join(parts) + "。"

    # 多条数据
    companies = list(set(row.get('stock_abbr', '') for row in data if row.get('stock_abbr')))
    if len(companies) == 1:
        return f"{companies[0]}共有{len(data)}条相关记录。"
    else:
        return f"查询到{len(data)}条记录，涉及{len(companies)}家公司。"


def _normalize_json_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _normalize_json_rows(rows: List[Dict]) -> List[Dict]:
    normalized = []
    for row in rows or []:
        normalized.append({key: _normalize_json_value(value) for key, value in row.items()})
    return normalized


def _append_interpretation_details(content: str, interpretation) -> str:
    sections = []
    for items in [
        getattr(interpretation, "insights", None),
        getattr(interpretation, "trends", None),
        getattr(interpretation, "comparisons", None),
        getattr(interpretation, "anomalies", None),
        getattr(interpretation, "recommendations", None),
    ]:
        if items:
            for item in items:
                if not item:
                    continue
                cleaned = str(item).strip()
                cleaned = re.sub(r"^[•\-\s]+", "", cleaned)
                sections.append(f"- {cleaned}")

    if not sections:
        return content
    return content + "\n\n" + "\n".join(sections)


def _detect_query_intent(query: str) -> Dict:
    """检测查询意图，决定使用哪些服务"""
    intent = {
        'use_db': True,
        'use_rag': False,
        'use_attribution': False,
        'is_multi_intent': False,
        'is_industry_query': False,
        'needs_calculation': False,
        'needs_comparison': False,
        'needs_ranking': False,
    }

    classified = intent_classifier.classify(query)
    if classified.intent == QueryIntent.RESEARCH_REPORT:
        intent['use_db'] = False
        intent['use_rag'] = True
    elif classified.intent == QueryIntent.HYBRID:
        intent['use_rag'] = True

    # 归因分析关键词
    attribution_keywords = ['原因', '为什么', '导致', '影响', '因素', '驱动', '解释']
    if any(kw in query for kw in attribution_keywords):
        intent['use_attribution'] = True
        intent['use_rag'] = True

    # 显式的研报/政策型问法，即使分类器偏保守也强制走RAG
    research_keywords = [
        '研报', '研究报告', '分析师', '评级', '强烈推荐', '买入', '增持',
        '政策', '行业趋势', '市场', '预测', '展望', '风险提示',
        '医保目录', '新增', '纳入医保', '产品有哪些', '哪些产品'
    ]
    if any(kw in query for kw in research_keywords):
        intent['use_rag'] = True

    # 纯研报/政策类问题默认不走数据库，避免被QueryAgent要求澄清
    if intent['use_rag'] and not any(
        kw in query for kw in [
            '营收', '收入', '利润', '净利润', '毛利率', '净利率', 'ROE',
            '资产', '负债', '现金流', '费用', '排名', '同比', '环比', '图'
        ]
    ):
        intent['use_db'] = False

    # 多意图检测
    multi_intent_patterns = [
        r'①.*②',
        r'第一.*第二',
        r'首先.*然后',
        r'并且.*同时',
        r'以及.*还有',
        r'列出.*并',
        r'筛选.*并',
        r'查询.*并',
        r'展示.*并',
        r'对比.*并',
    ]
    if any(re.search(p, query) for p in multi_intent_patterns):
        intent['is_multi_intent'] = True

    split_candidates = [seg.strip() for seg in re.split(r"[？?；;。!！]", query) if seg.strip()]
    if len(split_candidates) >= 2 and (query.count("？") + query.count("?") >= 1):
        # 单句问法常包含“展示/并生成图”，属于同一意图，不应误判多任务
        single_task_hint = (
            ("展示" in query or "给出" in query or "列出" in query)
            and ("并生成" in query or "并画" in query or "并绘制" in query or "并做可视化" in query or "并生成趋势图" in query)
            and any(token in query for token in ["趋势", "增长率", "同比", "环比", "折线图", "柱状图"])
        )
        if not single_task_hint:
            intent['is_multi_intent'] = True

    # 单公司（或单代码）趋势类描述，即使包含“对比”字样也不当作多意图
    one_code = len(re.findall(r'(?<!\d)\d{6}(?!\d)', query)) == 1
    if one_code and any(k in query for k in ["趋势", "折线图", "可视化", "同比", "增长率"]):
        intent['is_multi_intent'] = False

    # 行业级查询（无特定公司）
    industry_keywords = ['行业', '全部', '所有', '66家', '中药公司', '均值', '平均']
    company_patterns = [r'[一-龥]{2,4}(?:药业|制药|医药|集团|股份)',
                       r'\d{6}']
    has_company = any(re.search(p, query) for p in company_patterns)
    has_industry = any(kw in query for kw in industry_keywords)
    if has_industry and not has_company:
        intent['is_industry_query'] = True

    # 计算类查询
    calc_keywords = ['资产负债率', '周转率', '占比', '比例', '比值', '复合增长率']
    if any(kw in query for kw in calc_keywords):
        intent['needs_calculation'] = True

    # 对比类查询
    compare_keywords = ['对比', '比较', '相比', '差异', '高于', '低于']
    if any(kw in query for kw in compare_keywords):
        intent['needs_comparison'] = True

    # 排名类查询
    rank_keywords = ['排名', '前', 'top', '最高', '最低', '最大', '最小']
    if any(kw in query.lower() for kw in rank_keywords):
        intent['needs_ranking'] = True

    return intent


def _extract_year_top_n(query: str) -> Tuple[int, int]:
    current_year = datetime.now().year
    year_match = re.search(r"(20\d{2})\s*年", query)
    year = int(year_match.group(1)) if year_match else current_year - 1

    top_n = 10
    top_match = re.search(r"top\s*(\d+)", query, re.IGNORECASE) or re.search(r"前\s*(\d+)", query)
    if top_match:
        top_n = int(top_match.group(1))
    elif "前十" in query:
        top_n = 10
    elif "前五" in query:
        top_n = 5
    return year, top_n


def _detect_period_from_query(query: str) -> str:
    if any(token in query for token in ["前三季度", "三季度", "Q3", "三季报"]):
        return "Q3"
    if any(token in query for token in ["上半年", "半年报", "中报", "H1"]):
        return "H1"
    if any(token in query for token in ["一季度", "Q1", "一季报"]):
        return "Q1"
    if any(token in query for token in ["二季度", "Q2"]):
        return "Q2"
    if any(token in query for token in ["四季度", "Q4", "四季报"]):
        return "Q4"
    return "FY"


def _format_amount_10k(value: Optional[float]) -> str:
    if value is None:
        return "-"
    numeric = float(value)
    if abs(numeric) >= 100000:
        return f"{numeric / 10000:.2f}亿元"
    return f"{numeric:.2f}万元"


def _format_pct(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{float(value):.2f}%"


def _is_topn_yoy_chain_query(query: str) -> bool:
    query_lower = query.lower()
    has_top = (
        ("top" in query_lower)
        or ("前十" in query)
        or ("前10" in query)
        or ("前五" in query)
        or ("前5" in query)
        or bool(re.search(r"前\s*\d+", query))
    )
    has_profit = "利润" in query
    has_yoy = "同比" in query
    has_max = ("最大" in query) or ("最高" in query)
    return has_top and has_profit and has_yoy and has_max


def _run_topn_yoy_chain_query(question: str, session_id: str):
    year, top_n = _extract_year_top_n(question)
    requested_period = _detect_period_from_query(question)
    prev_year = year - 1
    period_rank_map = {"Q1": 1, "Q2": 2, "H1": 2, "Q3": 3, "Q4": 4, "FY": 4}

    base_sql = f"""
    WITH ranked AS (
        SELECT
            stock_code,
            stock_abbr,
            report_year,
            report_period,
            total_profit,
            total_operating_revenue,
            ROW_NUMBER() OVER (ORDER BY total_profit DESC) AS rn
        FROM income_sheet
        WHERE report_year = :year
          AND report_period LIKE :period_like
          AND total_profit IS NOT NULL
    ),
    topn AS (
        SELECT * FROM ranked WHERE rn <= :top_n
    ),
    prev_income AS (
        SELECT
            stock_code,
            total_profit,
            total_operating_revenue,
            CASE
                WHEN report_period LIKE '%FY' THEN 4
                WHEN report_period LIKE '%Q4' THEN 4
                WHEN report_period LIKE '%Q3' THEN 3
                WHEN report_period LIKE '%H1' THEN 2
                WHEN report_period LIKE '%Q2' THEN 2
                WHEN report_period LIKE '%Q1' THEN 1
                ELSE 0
            END AS pr,
            ROW_NUMBER() OVER (
                PARTITION BY stock_code
                ORDER BY
                    CASE
                        WHEN report_period LIKE '%FY' THEN 4
                        WHEN report_period LIKE '%Q4' THEN 4
                        WHEN report_period LIKE '%Q3' THEN 3
                        WHEN report_period LIKE '%H1' THEN 2
                        WHEN report_period LIKE '%Q2' THEN 2
                        WHEN report_period LIKE '%Q1' THEN 1
                        ELSE 0
                    END DESC,
                    report_period DESC
            ) AS rn
        FROM income_sheet
        WHERE report_year = :prev_year
          AND (
              CASE
                  WHEN report_period LIKE '%FY' THEN 4
                  WHEN report_period LIKE '%Q4' THEN 4
                  WHEN report_period LIKE '%Q3' THEN 3
                  WHEN report_period LIKE '%H1' THEN 2
                  WHEN report_period LIKE '%Q2' THEN 2
                  WHEN report_period LIKE '%Q1' THEN 1
                  ELSE 0
              END
          ) <= :target_rank
    ),
    prev_income_best AS (
        SELECT
            stock_code,
            total_profit AS prev_total_profit,
            total_operating_revenue AS prev_total_operating_revenue
        FROM prev_income
        WHERE rn = 1
    ),
    core_curr AS (
        SELECT
            stock_code,
            total_operating_revenue,
            operating_revenue_yoy_growth,
            net_profit_10k_yuan,
            net_profit_yoy_growth,
            CASE
                WHEN report_period LIKE '%FY' THEN 4
                WHEN report_period LIKE '%Q4' THEN 4
                WHEN report_period LIKE '%Q3' THEN 3
                WHEN report_period LIKE '%H1' THEN 2
                WHEN report_period LIKE '%Q2' THEN 2
                WHEN report_period LIKE '%Q1' THEN 1
                ELSE 0
            END AS pr,
            ROW_NUMBER() OVER (
                PARTITION BY stock_code
                ORDER BY
                    CASE
                        WHEN report_period LIKE '%FY' THEN 4
                        WHEN report_period LIKE '%Q4' THEN 4
                        WHEN report_period LIKE '%Q3' THEN 3
                        WHEN report_period LIKE '%H1' THEN 2
                        WHEN report_period LIKE '%Q2' THEN 2
                        WHEN report_period LIKE '%Q1' THEN 1
                        ELSE 0
                    END DESC,
                    report_period DESC
            ) AS rn
        FROM core_performance_indicators_sheet
        WHERE report_year = :year
          AND (
              CASE
                  WHEN report_period LIKE '%FY' THEN 4
                  WHEN report_period LIKE '%Q4' THEN 4
                  WHEN report_period LIKE '%Q3' THEN 3
                  WHEN report_period LIKE '%H1' THEN 2
                  WHEN report_period LIKE '%Q2' THEN 2
                  WHEN report_period LIKE '%Q1' THEN 1
                  ELSE 0
              END
          ) <= :target_rank
    ),
    core_curr_best AS (
        SELECT
            stock_code,
            total_operating_revenue AS core_total_operating_revenue,
            operating_revenue_yoy_growth AS core_revenue_yoy,
            net_profit_10k_yuan AS core_net_profit,
            net_profit_yoy_growth AS core_net_profit_yoy
        FROM core_curr
        WHERE rn = 1
    ),
    core_prev AS (
        SELECT
            stock_code,
            total_operating_revenue,
            net_profit_10k_yuan,
            CASE
                WHEN report_period LIKE '%FY' THEN 4
                WHEN report_period LIKE '%Q4' THEN 4
                WHEN report_period LIKE '%Q3' THEN 3
                WHEN report_period LIKE '%H1' THEN 2
                WHEN report_period LIKE '%Q2' THEN 2
                WHEN report_period LIKE '%Q1' THEN 1
                ELSE 0
            END AS pr,
            ROW_NUMBER() OVER (
                PARTITION BY stock_code
                ORDER BY
                    CASE
                        WHEN report_period LIKE '%FY' THEN 4
                        WHEN report_period LIKE '%Q4' THEN 4
                        WHEN report_period LIKE '%Q3' THEN 3
                        WHEN report_period LIKE '%H1' THEN 2
                        WHEN report_period LIKE '%Q2' THEN 2
                        WHEN report_period LIKE '%Q1' THEN 1
                        ELSE 0
                    END DESC,
                    report_period DESC
            ) AS rn
        FROM core_performance_indicators_sheet
        WHERE report_year = :prev_year
          AND (
              CASE
                  WHEN report_period LIKE '%FY' THEN 4
                  WHEN report_period LIKE '%Q4' THEN 4
                  WHEN report_period LIKE '%Q3' THEN 3
                  WHEN report_period LIKE '%H1' THEN 2
                  WHEN report_period LIKE '%Q2' THEN 2
                  WHEN report_period LIKE '%Q1' THEN 1
                  ELSE 0
              END
          ) <= :target_rank
    ),
    core_prev_best AS (
        SELECT
            stock_code,
            total_operating_revenue AS prev_core_total_operating_revenue,
            net_profit_10k_yuan AS prev_core_net_profit
        FROM core_prev
        WHERE rn = 1
    )
    SELECT
        t.rn AS ranking,
        t.stock_code,
        t.stock_abbr,
        t.report_year,
        t.report_period,
        t.total_profit,
        COALESCE(t.total_operating_revenue, cc.core_total_operating_revenue) AS total_operating_revenue,
        pi.prev_total_profit,
        pi.prev_total_operating_revenue,
        COALESCE(
            CASE
                WHEN pi.prev_total_profit IS NULL OR pi.prev_total_profit = 0 THEN NULL
                ELSE (t.total_profit - pi.prev_total_profit) / ABS(pi.prev_total_profit) * 100
            END,
            cc.core_net_profit_yoy,
            CASE
                WHEN cp.prev_core_net_profit IS NULL OR cp.prev_core_net_profit = 0 OR cc.core_net_profit IS NULL THEN NULL
                ELSE (cc.core_net_profit - cp.prev_core_net_profit) / ABS(cp.prev_core_net_profit) * 100
            END
        ) AS profit_yoy,
        COALESCE(
            CASE
                WHEN pi.prev_total_operating_revenue IS NULL OR pi.prev_total_operating_revenue = 0
                     OR t.total_operating_revenue IS NULL THEN NULL
                ELSE (t.total_operating_revenue - pi.prev_total_operating_revenue) / ABS(pi.prev_total_operating_revenue) * 100
            END,
            cc.core_revenue_yoy,
            CASE
                WHEN cp.prev_core_total_operating_revenue IS NULL OR cp.prev_core_total_operating_revenue = 0
                     OR cc.core_total_operating_revenue IS NULL THEN NULL
                ELSE (cc.core_total_operating_revenue - cp.prev_core_total_operating_revenue) / ABS(cp.prev_core_total_operating_revenue) * 100
            END
        ) AS revenue_yoy
    FROM topn t
    LEFT JOIN prev_income_best pi ON pi.stock_code = t.stock_code
    LEFT JOIN core_curr_best cc ON cc.stock_code = t.stock_code
    LEFT JOIN core_prev_best cp ON cp.stock_code = t.stock_code
    ORDER BY t.rn ASC
    """

    period_candidates = [requested_period]
    for p in ["FY", "Q3", "H1", "Q2", "Q1"]:
        if p not in period_candidates:
            period_candidates.append(p)

    used_period = requested_period
    rows = []
    with get_session() as db:
        for period in period_candidates:
            params = {
                "year": year,
                "prev_year": prev_year,
                "period_like": f"%{period}",
                "target_rank": period_rank_map.get(period, 4),
                "top_n": top_n
            }
            rows = db.execute(text(base_sql), params).mappings().all()
            if rows:
                used_period = period
                break

    data = _normalize_json_rows([dict(row) for row in rows])
    if not data:
        return jsonify({
            "success": False,
            "session_id": session_id,
            "question": question,
            "sql": base_sql,
            "data": [],
            "A": {
                "content": f"未找到{year}年可用利润排名数据，请确认该期数据是否已入库。",
                "image": [],
                "references": []
            }
        })

    lines = [f"{year}年{used_period}利润最高Top{len(data)}企业及同比情况：", ""]
    best_company = None
    best_metric = None
    best_value = None

    for row in data:
        company = row.get("stock_abbr") or "-"
        code = row.get("stock_code") or "-"
        ranking = row.get("ranking") or "-"
        total_profit = _format_amount_10k(row.get("total_profit")) if row.get("total_profit") is not None else "暂无数据"
        revenue = _format_amount_10k(row.get("total_operating_revenue")) if row.get("total_operating_revenue") is not None else "暂无数据"
        profit_yoy = _format_pct(row.get("profit_yoy")) if row.get("profit_yoy") is not None else "暂无同比数据"
        revenue_yoy = _format_pct(row.get("revenue_yoy")) if row.get("revenue_yoy") is not None else "暂无同比数据"

        lines.append(f"{ranking}. {company}（{code}）")
        lines.append(f"   利润：{total_profit}；利润同比：{profit_yoy}")
        lines.append(f"   销售额：{revenue}；销售额同比：{revenue_yoy}")

        for metric_name, metric_value in [("利润同比", row.get("profit_yoy")), ("销售额同比", row.get("revenue_yoy"))]:
            if metric_value is None:
                continue
            metric_float = float(metric_value)
            if best_value is None or metric_float > best_value:
                best_value = metric_float
                best_company = company
                best_metric = metric_name

    if best_company is not None and best_metric is not None:
        lines.append("")
        lines.append(f"年同比上涨幅度最大：{best_company}（{best_metric}，{best_value:.2f}%）。")
    else:
        lines.append("")
        lines.append("年同比上涨幅度最大：样本中无可计算同比数据。")

    content = "\n".join(lines)
    query_agent.add_to_history(session_id, question, content)
    _append_session_messages(
        session_id,
        question,
        content,
        answer_images=[],
        answer_references=[],
        answer_sql=base_sql
    )

    return jsonify({
        "success": True,
        "session_id": session_id,
        "question": question,
        "sql": base_sql,
        "data": data,
        "A": {
            "content": content,
            "image": [],
            "references": []
        }
    })


@app.route('/')
def index():
    return send_from_directory('templates', 'index.html')


@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('templates/static', filename)


@app.route('/result/<path:filename>')
def serve_result(filename):
    return send_from_directory(RESULT_DIR, filename)


@app.route('/api/sessions', methods=['GET'])
def list_sessions():
    try:
        with _SESSIONS_LOCK:
            store = _load_session_store()
            session_items = list(store.values())

        session_items.sort(key=lambda x: x.get("updated_at") or x.get("created_at") or "", reverse=True)
        sessions_view = [
            {
                "id": item.get("id"),
                "title": item.get("title") or "新对话",
                "created_at": item.get("created_at"),
                "updated_at": item.get("updated_at"),
                "message_count": len(item.get("history", []))
            }
            for item in session_items
            if item.get("id")
        ]

        return jsonify({"success": True, "sessions": sessions_view})
    except Exception as e:
        logger.error(f"获取会话列表失败: {e}")
        return jsonify({"success": False, "error": str(e), "sessions": []})


@app.route('/api/sessions', methods=['POST'])
def create_session():
    try:
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id") or str(uuid.uuid4())
        title = payload.get("title")
        record = _ensure_session_record(session_id, title)

        return jsonify({
            "success": True,
            "session_id": record["id"],
            "session": {
                "id": record["id"],
                "title": record.get("title") or "新对话",
                "created_at": record.get("created_at"),
                "updated_at": record.get("updated_at"),
                "message_count": len(record.get("history", []))
            }
        })
    except Exception as e:
        logger.error(f"创建会话失败: {e}")
        return jsonify({"success": False, "error": str(e)})


@app.route('/api/sessions/<session_id>/history', methods=['GET'])
def get_session_history(session_id: str):
    try:
        with _SESSIONS_LOCK:
            store = _load_session_store()
            record = store.get(session_id)

        if not record:
            return jsonify({
                "success": True,
                "session_id": session_id,
                "title": "新对话",
                "history": []
            })

        return jsonify({
            "success": True,
            "session_id": session_id,
            "title": record.get("title") or "新对话",
            "history": record.get("history", [])
        })
    except Exception as e:
        logger.error(f"获取会话历史失败: {e}")
        return jsonify({"success": False, "error": str(e), "history": []})


@app.route('/api/sessions/<session_id>', methods=['DELETE'])
def delete_session(session_id: str):
    try:
        with _SESSIONS_LOCK:
            store = _load_session_store()
            existed = session_id in store
            if existed:
                del store[session_id]
                _save_session_store(store)

        query_agent.clear_context(session_id)
        return jsonify({"success": True, "deleted": existed, "session_id": session_id})
    except Exception as e:
        logger.error(f"删除会话失败: {e}")
        return jsonify({"success": False, "error": str(e)})


@app.route('/api/query', methods=['POST'])
def query():
    try:
        data = request.get_json()
        question = data.get('question', '').strip()
        session_id = data.get('session_id', str(uuid.uuid4()))

        if not question:
            return jsonify({'success': False, 'error': '请输入问题'})

        _ensure_session_record(session_id)
        _hydrate_query_agent_history(session_id)

        logger.info(f"收到问题: {question}")

        # 检测意图
        intent_strategy = _detect_query_intent(question)
        logger.info(f"意图检测: {intent_strategy}")

        # 处理多意图查询
        if intent_strategy['is_multi_intent']:
            return _handle_multi_intent_query(question, session_id, intent_strategy)

        # 构建响应
        response_data = {
            'success': True,
            'session_id': session_id,
            'question': question,
            'sql': None,
            'data': [],
            'A': {
                'content': '',
                'image': [],
                'references': []
            }
        }

        result = None
        if intent_strategy['use_db']:
            result = query_agent.process_query(
                question=question,
                question_id=f"web_{datetime.now().strftime('%H%M%S')}",
                session_id=session_id
            )

            response_data['success'] = result.success or result.clarification_needed
            response_data['sql'] = result.sql if result.sql else None
            response_data['data'] = _normalize_json_rows(result.data[:50] if result.data else [])

            if result.success and result.data:
                if result.interpretation and result.interpretation.summary:
                    response_data['A']['content'] = result.interpretation.summary
                    response_data['A']['content'] = _append_interpretation_details(
                        response_data['A']['content'],
                        result.interpretation
                    )
                else:
                    response_data['A']['content'] = _generate_natural_summary(response_data['data'], question)
            elif result.success:
                response_data['success'] = True
                response_data['A']['content'] = (
                    result.interpretation.summary
                    if result.interpretation and result.interpretation.summary
                    else "当前库中未检索到满足条件的记录。"
                )
            elif result.clarification_needed:
                response_data['A']['content'] = result.clarification_question or "请补充更多查询信息。"
            else:
                response_data['success'] = False
                response_data['A']['content'] = result.error_message or "当前库中未检索到满足条件的记录。"

            if result.chart_result and result.chart_result.file_path:
                chart_filename = Path(result.chart_result.file_path).name
                response_data['A']['image'].append(f"./result/web_charts/{chart_filename}")
        else:
            response_data['A']['content'] = "正在检索研报知识库。"

        # RAG增强
        if intent_strategy['use_rag']:
            try:
                rag_result = rag_service.query_with_context(question)
                if rag_result.sources:
                    for src in rag_result.sources[:3]:
                        source_path = src.get("source", "")
                        if source_path and not source_path.startswith("./"):
                            if "附件5" in source_path or "研报" in source_path:
                                source_path = "./" + source_path.replace("\\", "/")
                            else:
                                source_path = f"./附件5：研报数据/{source_path}"

                        highlight = src.get("highlight", "")
                        paper_image = src.get("chart_name", "")
                        if not paper_image:
                            image_match = re.search(r'(图表?\s*\d+[：:].{0,50})', highlight)
                            if image_match:
                                paper_image = image_match.group(1)

                        response_data['A']['references'].append({
                            "paper_path": source_path,
                            "text": highlight[:300] if highlight else "",
                            "paper_image": paper_image
                        })

                    if rag_result.answer:
                        if response_data['A']['content'] and response_data['A']['content'] != "正在检索研报知识库。":
                            response_data['A']['content'] += f"\n\n【研报参考】{rag_result.answer}"
                        else:
                            response_data['A']['content'] = rag_result.answer
                elif not result:
                    response_data['success'] = False
                    response_data['A']['content'] = "未找到相关研报信息。"
            except Exception as e:
                logger.warning(f"RAG查询失败: {e}")
                if not response_data['A']['content']:
                    response_data['success'] = False
                    response_data['A']['content'] = f"研报查询失败：{e}"

        # 归因分析
        if intent_strategy['use_attribution'] and result and result.data:
            try:
                attribution_result = attribution_service.analyze(question, result.data)
                if attribution_result:
                    response_data['A']['content'] += f"\n\n【原因分析】{attribution_result}"
            except Exception as e:
                logger.warning(f"归因分析失败: {e}")

        if not response_data['A']['content']:
            response_data['success'] = False
            response_data['A']['content'] = "当前库中未检索到满足条件的记录。"

        query_agent.add_to_history(session_id, question, response_data['A']['content'])
        _append_session_messages(
            session_id,
            question,
            response_data['A']['content'],
            answer_images=response_data['A'].get('image', []) or [],
            answer_references=response_data['A'].get('references', []) or [],
            answer_sql=response_data.get('sql')
        )
        return jsonify(response_data)

    except Exception as e:
        logger.error(f"查询处理失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'session_id': session_id if 'session_id' in locals() else None,
            'error': str(e),
            'A': {
                'content': f"抱歉，查询出错：{str(e)}",
                'image': [],
                'references': []
            }
        })


def _handle_multi_intent_query(question: str, session_id: str, intent_strategy: Dict) -> Dict:
    """处理多意图查询"""
    try:
        if _is_topn_yoy_chain_query(question):
            return _run_topn_yoy_chain_query(question, session_id)

        task_graph = task_planner.plan(question)
        logger.info(f"任务规划: {len(task_graph.nodes)} 个子任务")
        execution_results = task_executor.execute(task_graph)

        results = []
        all_data = []
        all_references = []
        all_images = []

        for task_id in task_graph.execution_order:
            task_result = execution_results.get(task_id)
            if not task_result or not task_result.success:
                continue

            payload = task_result.result or {}
            interpretation = payload.get("interpretation") or payload.get("summary") or payload.get("answer")
            if interpretation:
                results.append(interpretation)
            all_data.extend(payload.get("data", []) or [])

            for image_path in payload.get("images", []) or []:
                if image_path:
                    chart_filename = Path(image_path).name
                    all_images.append(f"./result/web_charts/{chart_filename}")

            if task_result.references:
                all_references.extend(task_result.references)

        if not results and all_data:
            combined_content = _generate_natural_summary(_normalize_json_rows(all_data[:50]), question)
        else:
            combined_content = "\n\n".join(dict.fromkeys(results)) if results else "多意图查询处理完成。"

        query_agent.add_to_history(session_id, question, combined_content)
        _append_session_messages(
            session_id,
            question,
            combined_content,
            answer_images=all_images,
            answer_references=all_references,
            answer_sql=None
        )

        return jsonify({
            'success': True,
            'session_id': session_id,
            'question': question,
            'sql': None,
            'data': all_data[:50],
            'A': {
                'content': combined_content,
                'image': all_images,
                'references': all_references
            }
        })

    except Exception as e:
        logger.error(f"多意图查询处理失败: {e}")
        # 降级为普通查询
        result = query_agent.process_query(question=question, session_id=session_id)
        fallback_content = result.interpretation.summary if result.interpretation else str(result.error_message)
        query_agent.add_to_history(session_id, question, fallback_content)
        _append_session_messages(
            session_id,
            question,
            fallback_content,
            answer_images=[],
            answer_references=[],
            answer_sql=result.sql
        )
        return jsonify({
            'success': result.success,
            'session_id': session_id,
            'question': question,
            'sql': result.sql,
            'data': result.data[:50] if result.data else [],
            'A': {
                'content': fallback_content,
                'image': [],
                'references': []
            }
        })


@app.route('/api/companies', methods=['GET'])
def get_companies():
    try:
        session = get_session()
        companies = session.query(
            CompanyInfo.stock_code,
            CompanyInfo.stock_abbr,
            CompanyInfo.company_name
        ).all()
        session.close()

        return jsonify({
            'success': True,
            'data': [
                {
                    'stock_code': c.stock_code,
                    'stock_abbr': c.stock_abbr,
                    'company_name': c.company_name
                }
                for c in companies
            ]
        })
    except Exception as e:
        logger.error(f"获取公司列表失败: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/stats', methods=['GET'])
def get_stats():
    try:
        session = get_session()

        company_count = session.query(func.count(CompanyInfo.stock_code)).scalar() or 0
        report_count = session.query(func.count(CorePerformanceIndicatorsSheet.serial_number)).scalar() or 0

        latest_period = session.query(
            CorePerformanceIndicatorsSheet.report_year,
            CorePerformanceIndicatorsSheet.report_period
        ).order_by(
            desc(CorePerformanceIndicatorsSheet.report_year),
            desc(CorePerformanceIndicatorsSheet.report_period)
        ).first()

        session.close()

        return jsonify({
            'success': True,
            'data': {
                'company_count': company_count,
                'report_count': report_count,
                'latest_period': f"{latest_period[0]}年{latest_period[1]}" if latest_period else "无数据"
            }
        })
    except Exception as e:
        logger.error(f"获取统计信息失败: {e}")
        # 返回真实错误，不伪造数据
        return jsonify({
            'success': False,
            'error': str(e),
            'data': {
                'company_count': 0,
                'report_count': 0,
                'latest_period': "数据库连接失败"
            }
        })


@app.route('/api/clear_session', methods=['POST'])
def clear_session():
    try:
        data = request.get_json()
        session_id = data.get('session_id', 'default')
        query_agent.clear_context(session_id)
        return jsonify({'success': True, 'message': '会话已清除'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/export', methods=['POST'])
def export_report():
    try:
        data = request.get_json()
        table_type = data.get('table_type', 'core')
        report_year = data.get('report_year', 2025)

        session = get_session()

        table_map = {
            'core': CorePerformanceIndicatorsSheet,
            'balance': BalanceSheet,
            'income': IncomeSheet,
            'cashflow': CashFlowSheet
        }

        model = table_map.get(table_type, CorePerformanceIndicatorsSheet)
        results = session.query(model).filter(model.report_year == report_year).all()

        data = []
        for row in results:
            row_dict = {}
            for column in model.__table__.columns:
                value = getattr(row, column.name)
                if value is not None:
                    if isinstance(value, datetime):
                        row_dict[column.name] = value.strftime('%Y-%m-%d %H:%M:%S')
                    elif isinstance(value, float):
                        row_dict[column.name] = round(value, 4) if abs(value) < 1000 else round(value, 2)
                    else:
                        row_dict[column.name] = value
                else:
                    row_dict[column.name] = None
            data.append(row_dict)

        session.close()

        import pandas as pd
        df = pd.DataFrame(data)

        export_file = Path(RESULT_DIR) / f'report_{table_type}_{report_year}.xlsx'
        df.to_excel(export_file, index=False, engine='openpyxl')

        return jsonify({
            'success': True,
            'file': str(export_file),
            'message': f'报表已导出到 {export_file}'
        })
    except Exception as e:
        logger.error(f"导出报表失败: {e}")
        return jsonify({'success': False, 'error': str(e)})


if __name__ == '__main__':
    logger.info("初始化数据库...")
    init_db()

    print("=" * 60)
    print("财报智能问数助手 Web服务启动")
    print("访问地址: http://localhost:5001")
    print("=" * 60)

    app.run(host='0.0.0.0', port=5001, debug=False, threaded=True)
