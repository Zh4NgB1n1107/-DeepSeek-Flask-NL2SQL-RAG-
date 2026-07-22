import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List

from sqlalchemy import text
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.database import get_db_context, init_db  # noqa: E402
from app.core.config import settings  # noqa: E402


TABLE_CONFIG = {
    "core_performance_indicators_sheet": {
        "name": "核心业绩表",
        "key_fields": [
            "eps",
            "total_operating_revenue",
            "net_profit_10k_yuan",
            "roe",
            "operating_revenue_yoy_growth",
            "net_profit_yoy_growth",
        ],
    },
    "balance_sheet": {
        "name": "资产负债表",
        "key_fields": [
            "asset_total_assets",
            "liability_total_liabilities",
            "equity_total_owners_equity",
            "asset_cash_and_cash_equivalents",
            "asset_inventory",
            "asset_accounts_receivable",
        ],
    },
    "income_sheet": {
        "name": "利润表",
        "key_fields": [
            "total_operating_revenue",
            "operating_profit",
            "total_profit",
            "net_profit",
            "operating_expense_selling_expenses",
            "operating_expense_rnd_expenses",
        ],
    },
    "cash_flow_sheet": {
        "name": "现金流量表",
        "key_fields": [
            "operating_cf_net_amount",
            "investing_cf_net_amount",
            "financing_cf_net_amount",
        ],
    },
}


def _safe_scalar(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except Exception:
        return 0.0


def validate_table(db, table: str, conf: Dict[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "table": table,
        "table_name": conf["name"],
        "total_rows": 0,
        "duplicate_key_rows": 0,
        "period_format_invalid_rows": 0,
        "stock_code_invalid_rows": 0,
        "field_fill_rates": {},
        "suspicious_large_values": [],
    }

    total_rows = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0
    result["total_rows"] = int(total_rows)

    dup_sql = f"""
    SELECT COUNT(*) FROM (
        SELECT stock_code, report_period, COUNT(*) AS c
        FROM {table}
        GROUP BY stock_code, report_period
        HAVING COUNT(*) > 1
    ) t
    """
    result["duplicate_key_rows"] = int(db.execute(text(dup_sql)).scalar() or 0)

    period_invalid_sql = f"""
    SELECT COUNT(*) FROM {table}
    WHERE report_period IS NULL
       OR report_period = ''
       OR report_period NOT REGEXP '^[0-9]{{4}}(FY|Q1|H1|Q3)$'
    """
    result["period_format_invalid_rows"] = int(db.execute(text(period_invalid_sql)).scalar() or 0)

    stock_invalid_sql = f"""
    SELECT COUNT(*) FROM {table}
    WHERE stock_code IS NULL
       OR stock_code = ''
       OR stock_code NOT REGEXP '^[0-9]{{6}}$'
    """
    result["stock_code_invalid_rows"] = int(db.execute(text(stock_invalid_sql)).scalar() or 0)

    for field in conf["key_fields"]:
        fill_sql = text(
            f"SELECT COUNT(*) FROM {table} "
            f"WHERE {field} IS NOT NULL"
        )
        filled = int(db.execute(fill_sql).scalar() or 0)
        rate = (filled / total_rows * 100.0) if total_rows > 0 else 0.0
        result["field_fill_rates"][field] = {
            "filled_rows": filled,
            "fill_rate_percent": round(rate, 2),
        }

        suspicious_sql = text(
            f"""
            SELECT stock_code, stock_abbr, report_period, {field} AS value
            FROM {table}
            WHERE {field} IS NOT NULL
              AND ABS({field}) > 100000000
            ORDER BY ABS({field}) DESC
            LIMIT 8
            """
        )
        rows = db.execute(suspicious_sql).fetchall()
        for r in rows:
            result["suspicious_large_values"].append(
                {
                    "field": field,
                    "stock_code": str(r[0]),
                    "stock_abbr": str(r[1]) if r[1] is not None else "",
                    "report_period": str(r[2]),
                    "value": _safe_scalar(r[3]),
                }
            )

    return result


def build_summary(table_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    summary = {
        "tables": len(table_results),
        "total_rows_all_tables": 0,
        "tables_with_duplicates": 0,
        "tables_with_invalid_period": 0,
        "tables_with_invalid_stock_code": 0,
        "low_fill_fields": [],
    }

    for tr in table_results:
        summary["total_rows_all_tables"] += tr["total_rows"]
        if tr["duplicate_key_rows"] > 0:
            summary["tables_with_duplicates"] += 1
        if tr["period_format_invalid_rows"] > 0:
            summary["tables_with_invalid_period"] += 1
        if tr["stock_code_invalid_rows"] > 0:
            summary["tables_with_invalid_stock_code"] += 1

        for field, stat in tr["field_fill_rates"].items():
            if stat["fill_rate_percent"] < 50:
                summary["low_fill_fields"].append(
                    {
                        "table": tr["table"],
                        "field": field,
                        "fill_rate_percent": stat["fill_rate_percent"],
                    }
                )

    summary["low_fill_fields"] = sorted(
        summary["low_fill_fields"], key=lambda x: x["fill_rate_percent"]
    )
    return summary


def render_text(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("=" * 80)
    lines.append("ETL数据库校验报告")
    lines.append("=" * 80)
    lines.append(f"时间: {report['generated_at']}")
    lines.append(f"数据库: {report['database']}")
    lines.append("")

    s = report["summary"]
    lines.append("总体概览:")
    lines.append(f"- 表数量: {s['tables']}")
    lines.append(f"- 总记录数: {s['total_rows_all_tables']}")
    lines.append(f"- 存在重复键的表: {s['tables_with_duplicates']}")
    lines.append(f"- 存在期次格式异常的表: {s['tables_with_invalid_period']}")
    lines.append(f"- 存在股票代码异常的表: {s['tables_with_invalid_stock_code']}")
    lines.append(f"- 低填充(<50%)字段数: {len(s['low_fill_fields'])}")
    lines.append("")

    for tr in report["tables"]:
        lines.append(f"[{tr['table_name']}] {tr['table']}")
        lines.append(f"  - total_rows: {tr['total_rows']}")
        lines.append(f"  - duplicate_key_rows: {tr['duplicate_key_rows']}")
        lines.append(f"  - period_format_invalid_rows: {tr['period_format_invalid_rows']}")
        lines.append(f"  - stock_code_invalid_rows: {tr['stock_code_invalid_rows']}")
        lines.append("  - key field fill rates:")
        for field, stat in tr["field_fill_rates"].items():
            lines.append(
                f"    * {field}: {stat['filled_rows']}/{tr['total_rows']} "
                f"({stat['fill_rate_percent']}%)"
            )
        lines.append(f"  - suspicious_large_values: {len(tr['suspicious_large_values'])}")
        lines.append("")

    if s["low_fill_fields"]:
        lines.append("低填充字段（<50%）:")
        for item in s["low_fill_fields"][:80]:
            lines.append(
                f"- {item['table']}.{item['field']}: {item['fill_rate_percent']}%"
            )
        lines.append("")

    lines.append("说明:")
    lines.append("- 空值多不一定全是错误，可能是该报告期未披露；但关键字段长期低填充通常意味着提取/映射有问题。")
    lines.append("- suspicious_large_values 用于发现单位换算异常（例如万元/亿元混淆）。")
    lines.append("=" * 80)
    return "\n".join(lines)


def main() -> None:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(__file__).parent.parent / "logs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / f"db_validation_{ts}.json"
    out_txt = out_dir / f"db_validation_{ts}.txt"

    init_db()

    report: Dict[str, Any] = {
        "generated_at": datetime.now().isoformat(),
        "database": settings.DB_NAME,
        "tables": [],
        "summary": {},
    }

    with get_db_context() as db:
        for table, conf in TABLE_CONFIG.items():
            report["tables"].append(validate_table(db, table, conf))

    report["summary"] = build_summary(report["tables"])

    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    out_txt.write_text(render_text(report), encoding="utf-8")

    logger.info(f"数据库校验完成: {out_json}")
    logger.info(f"文本报告: {out_txt}")


if __name__ == "__main__":
    main()

