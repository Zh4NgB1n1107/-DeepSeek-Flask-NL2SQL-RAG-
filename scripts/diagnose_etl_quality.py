import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List
from decimal import Decimal

from sqlalchemy import text
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.database import get_db_context, init_db  # noqa: E402
from app.core.config import settings  # noqa: E402


def _rows_to_dicts(rows, keys: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in rows:
        d = {}
        for i, k in enumerate(keys):
            v = r[i]
            if hasattr(v, "isoformat"):
                v = v.isoformat()
            d[k] = v
        out.append(d)
    return out


def _to_jsonable(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_jsonable(x) for x in obj]
    if isinstance(obj, tuple):
        return [_to_jsonable(x) for x in obj]
    return obj


def collect_db_diagnostics() -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "database": settings.DB_NAME,
        "generated_at": datetime.now().isoformat(),
        "overview": {},
        "gaps": {},
        "samples": {},
    }

    with get_db_context() as db:
        # 总体行数
        for table in [
            "core_performance_indicators_sheet",
            "balance_sheet",
            "income_sheet",
            "cash_flow_sheet",
        ]:
            cnt = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0
            report["overview"][table] = int(cnt)

        # 关键缺失：利润表净利润/营业利润
        sql_income_missing = text(
            """
            SELECT stock_code, stock_abbr, report_period, total_operating_revenue,
                   operating_profit, total_profit, net_profit
            FROM income_sheet
            WHERE operating_profit IS NULL OR net_profit IS NULL
            ORDER BY stock_code, report_period
            LIMIT 200
            """
        )
        rows = db.execute(sql_income_missing).fetchall()
        report["gaps"]["income_missing_profit_fields"] = _rows_to_dicts(
            rows,
            [
                "stock_code",
                "stock_abbr",
                "report_period",
                "total_operating_revenue",
                "operating_profit",
                "total_profit",
                "net_profit",
            ],
        )

        # 核心表有净利润但利润表无净利润
        sql_core_income_gap = text(
            """
            SELECT c.stock_code, c.stock_abbr, c.report_period,
                   c.net_profit_10k_yuan AS core_net_profit, i.net_profit AS income_net_profit
            FROM core_performance_indicators_sheet c
            LEFT JOIN income_sheet i
              ON c.stock_code = i.stock_code AND c.report_period = i.report_period
            WHERE c.net_profit_10k_yuan IS NOT NULL
              AND (i.net_profit IS NULL)
            ORDER BY c.stock_code, c.report_period
            LIMIT 200
            """
        )
        rows = db.execute(sql_core_income_gap).fetchall()
        report["gaps"]["core_has_netprofit_but_income_missing"] = _rows_to_dicts(
            rows,
            [
                "stock_code",
                "stock_abbr",
                "report_period",
                "core_net_profit",
                "income_net_profit",
            ],
        )

        # 核心表有总资产但资产负债表无总资产
        sql_core_balance_gap = text(
            """
            SELECT c.stock_code, c.stock_abbr, c.report_period,
                   c.asset_total_assets AS core_assets, b.asset_total_assets AS balance_assets
            FROM core_performance_indicators_sheet c
            LEFT JOIN balance_sheet b
              ON c.stock_code = b.stock_code AND c.report_period = b.report_period
            WHERE c.asset_total_assets IS NOT NULL
              AND (b.asset_total_assets IS NULL)
            ORDER BY c.stock_code, c.report_period
            LIMIT 200
            """
        )
        rows = db.execute(sql_core_balance_gap).fetchall()
        report["gaps"]["core_has_assets_but_balance_missing"] = _rows_to_dicts(
            rows,
            [
                "stock_code",
                "stock_abbr",
                "report_period",
                "core_assets",
                "balance_assets",
            ],
        )

        # 报告期分布
        sql_period_dist = text(
            """
            SELECT report_period, COUNT(*) AS cnt
            FROM core_performance_indicators_sheet
            GROUP BY report_period
            ORDER BY report_period
            """
        )
        rows = db.execute(sql_period_dist).fetchall()
        report["samples"]["core_period_distribution"] = _rows_to_dicts(
            rows, ["report_period", "count"]
        )

    return report


def collect_latest_etl_log_snippets(limit_each: int = 120) -> Dict[str, Any]:
    logs_dir = Path(__file__).parent.parent / "logs"
    log_files = sorted(logs_dir.glob("llm_etl_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not log_files:
        return {"latest_log": None, "errors": [], "warnings": []}

    latest = log_files[0]
    errors: List[str] = []
    warnings: List[str] = []
    with latest.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            up = line.upper()
            if "ERROR" in up or "TRACEBACK" in up or "处理失败" in line:
                errors.append(line.rstrip("\n"))
            elif "WARNING" in up or "警告" in line:
                warnings.append(line.rstrip("\n"))

    return {
        "latest_log": str(latest),
        "errors": errors[-limit_each:],
        "warnings": warnings[-limit_each:],
    }


def render_text(report: Dict[str, Any], log_part: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("=" * 100)
    lines.append("ETL质量深度诊断报告")
    lines.append("=" * 100)
    lines.append(f"时间: {report['generated_at']}")
    lines.append(f"数据库: {report['database']}")
    lines.append("")
    lines.append("表行数:")
    for k, v in report["overview"].items():
        lines.append(f"- {k}: {v}")
    lines.append("")

    lines.append("关键缺失统计:")
    for k, v in report["gaps"].items():
        lines.append(f"- {k}: {len(v)}")
    lines.append("")

    lines.append("示例缺失（最多前20条）:")
    for gap_name, items in report["gaps"].items():
        lines.append(f"[{gap_name}]")
        for item in items[:20]:
            lines.append(f"- {json.dumps(_to_jsonable(item), ensure_ascii=False)}")
        if not items:
            lines.append("- (none)")
        lines.append("")

    lines.append("报告期分布(core):")
    for item in report["samples"].get("core_period_distribution", []):
        lines.append(f"- {item['report_period']}: {item['count']}")
    lines.append("")

    lines.append(f"最新ETL日志: {log_part.get('latest_log')}")
    lines.append(f"错误行数: {len(log_part.get('errors', []))}")
    lines.append(f"警告行数: {len(log_part.get('warnings', []))}")
    lines.append("")
    lines.append("最近错误(最多40条):")
    for line in log_part.get("errors", [])[-40:]:
        lines.append(f"- {line}")
    if not log_part.get("errors"):
        lines.append("- (none)")
    lines.append("")
    lines.append("最近警告(最多40条):")
    for line in log_part.get("warnings", [])[-40:]:
        lines.append(f"- {line}")
    if not log_part.get("warnings"):
        lines.append("- (none)")
    lines.append("=" * 100)
    return "\n".join(lines)


def main() -> None:
    init_db()
    report = collect_db_diagnostics()
    log_part = collect_latest_etl_log_snippets()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(__file__).parent.parent / "logs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / f"etl_diagnose_{ts}.json"
    out_txt = out_dir / f"etl_diagnose_{ts}.txt"

    payload = _to_jsonable({"db_report": report, "log_report": log_part})
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_txt.write_text(render_text(report, log_part), encoding="utf-8")

    logger.info(f"诊断完成: {out_json}")
    logger.info(f"诊断文本: {out_txt}")


if __name__ == "__main__":
    main()
