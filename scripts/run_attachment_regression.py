import argparse
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from openpyxl import load_workbook


PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


FAILURE_PHRASES = [
    "未找到相关数据",
    "查询失败",
    "未知错误",
    "请补充更多查询信息",
    "请问您想",
    "抱歉，查询出错",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run attachment regression against the local web API.")
    parser.add_argument("--attachment", choices=["4", "6"], default="4", help="Attachment number to run.")
    parser.add_argument("--id-prefix", default="", help="Only run cases whose id starts with this prefix.")
    parser.add_argument("--question-type", default="", help="Only run rows whose question type contains this text.")
    parser.add_argument("--limit", type=int, default=0, help="Maximum number of cases to run.")
    parser.add_argument("--disable-llm", action="store_true", help="Disable LLM for deterministic local regression.")
    parser.add_argument("--output-dir", default="result/regression_reports", help="Directory for generated reports.")
    return parser.parse_args()


def get_attachment_path(attachment: str) -> Path:
    return PROJECT_ROOT / "正式数据" / f"附件{attachment}：问题汇总.xlsx"


def load_cases(workbook_path: Path, id_prefix: str = "", question_type_filter: str = "", limit: int = 0) -> List[Dict[str, Any]]:
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]

    cases: List[Dict[str, Any]] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        case_id, question_type, raw_question = row
        if not case_id or not raw_question:
            continue
        if id_prefix and not str(case_id).startswith(id_prefix):
            continue
        if question_type_filter and question_type_filter not in str(question_type):
            continue

        try:
            rounds = json.loads(raw_question)
        except json.JSONDecodeError:
            rounds = [{"Q": str(raw_question)}]

        questions = [item.get("Q", "").strip() for item in rounds if item.get("Q")]
        if not questions:
            continue

        cases.append({
            "id": str(case_id),
            "question_type": str(question_type),
            "questions": questions,
        })
        if limit and len(cases) >= limit:
            break

    return cases


def is_step_pass(response_json: Dict[str, Any]) -> bool:
    if not response_json.get("success"):
        return False
    content = response_json.get("A", {}).get("content", "") or ""
    return not any(phrase in content for phrase in FAILURE_PHRASES)


def run_cases(cases: List[Dict[str, Any]], disable_llm: bool) -> Dict[str, Any]:
    if disable_llm:
        os.environ["DEEPSEEK_API_KEY"] = ""

    from app.web.app import app

    client = app.test_client()
    results: List[Dict[str, Any]] = []

    for case in cases:
        session_id = f"regression_{case['id']}_{uuid.uuid4().hex[:8]}"
        step_results: List[Dict[str, Any]] = []
        case_pass = True

        for step_index, question in enumerate(case["questions"], start=1):
            response = client.post("/api/query", json={"question": question, "session_id": session_id})
            response_json = response.get_json() or {}
            step_pass = is_step_pass(response_json)
            case_pass = case_pass and step_pass

            step_results.append({
                "step": step_index,
                "question": question,
                "pass": step_pass,
                "success": response_json.get("success"),
                "content": response_json.get("A", {}).get("content", ""),
                "sql": response_json.get("sql"),
                "data_rows": len(response_json.get("data", []) or []),
                "images": response_json.get("A", {}).get("image", []),
            })

        results.append({
            "id": case["id"],
            "question_type": case["question_type"],
            "pass": case_pass,
            "steps": step_results,
        })

    passed = sum(1 for item in results if item["pass"])
    return {
        "summary": {
            "total_cases": len(results),
            "passed_cases": passed,
            "failed_cases": len(results) - passed,
            "pass_rate": round((passed / len(results) * 100), 2) if results else 0.0,
            "disable_llm": disable_llm,
        },
        "results": results,
    }


def save_reports(report: Dict[str, Any], output_dir: Path, attachment: str, suffix: str) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"attachment{attachment}_{suffix}_{timestamp}"

    json_path = output_dir / f"{base_name}.json"
    md_path = output_dir / f"{base_name}.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# Attachment {attachment} Regression Report",
        "",
        f"- Total cases: {report['summary']['total_cases']}",
        f"- Passed: {report['summary']['passed_cases']}",
        f"- Failed: {report['summary']['failed_cases']}",
        f"- Pass rate: {report['summary']['pass_rate']}%",
        f"- LLM disabled: {report['summary']['disable_llm']}",
        "",
        "## Failed Cases",
    ]

    failed_cases = [item for item in report["results"] if not item["pass"]]
    if not failed_cases:
        lines.append("")
        lines.append("No failed cases.")
    else:
        for case in failed_cases:
            lines.append("")
            lines.append(f"### {case['id']} {case['question_type']}")
            for step in case["steps"]:
                status = "PASS" if step["pass"] else "FAIL"
                lines.append(f"- [{status}] Q{step['step']}: {step['question']}")
                lines.append(f"  - content: {step['content']}")
                lines.append(f"  - rows: {step['data_rows']}")
                lines.append(f"  - sql: {step['sql']}")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {"json": json_path, "md": md_path}


def main() -> None:
    args = parse_args()
    workbook_path = get_attachment_path(args.attachment)
    cases = load_cases(workbook_path, args.id_prefix, args.question_type, args.limit)

    if not cases:
        raise SystemExit("No cases matched the provided filters.")

    suffix_parts = [args.id_prefix or "all"]
    if args.question_type:
        suffix_parts.append(args.question_type)
    suffix = "_".join(part.replace(" ", "_") for part in suffix_parts)

    report = run_cases(cases, disable_llm=args.disable_llm)
    paths = save_reports(report, PROJECT_ROOT / args.output_dir, args.attachment, suffix)

    print(json.dumps({
        "summary": report["summary"],
        "json_report": str(paths["json"]),
        "md_report": str(paths["md"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
