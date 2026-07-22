import sys
import json
import shutil
import argparse
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

sys.path.insert(0, ".")

from app.agents.query_agent import QueryAgent


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_XLSX = PROJECT_ROOT / "result" / "result_2.xlsx"
RESULT_DIR = PROJECT_ROOT / "result"


def _find_task2_input_file() -> Path:
    data_dir = PROJECT_ROOT / "正式数据"
    candidates = sorted(data_dir.glob("附件4*问题汇总*.xlsx"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"未找到任务二问题文件，目录: {data_dir}")


def _parse_question_rounds(raw_question: Any) -> List[Dict[str, str]]:
    rounds: Any
    if isinstance(raw_question, list):
        rounds = raw_question
    elif isinstance(raw_question, dict):
        rounds = [raw_question]
    elif isinstance(raw_question, str):
        text = raw_question.strip()
        if not text:
            rounds = []
        else:
            try:
                loaded = json.loads(text)
                if isinstance(loaded, list):
                    rounds = loaded
                elif isinstance(loaded, dict):
                    rounds = [loaded]
                else:
                    rounds = [{"Q": text}]
            except json.JSONDecodeError:
                rounds = [{"Q": text}]
    else:
        rounds = [] if pd.isna(raw_question) else [{"Q": str(raw_question)}]

    normalized = []
    for item in rounds:
        if isinstance(item, dict):
            normalized.append({"Q": str(item.get("Q", "")).strip()})
        else:
            normalized.append({"Q": str(item).strip()})
    return normalized


def _detect_chart_format(chart_types: List[str]) -> str:
    if not chart_types:
        return "无"
    dedup = list(dict.fromkeys(chart_types))
    return "、".join(dedup)


def _chart_type_to_cn(chart_type: str) -> str:
    mapping = {
        "line": "折线图",
        "bar": "柱状图",
        "pie": "饼图",
        "none": "无",
    }
    return mapping.get((chart_type or "").lower(), chart_type or "无")


def _copy_chart_to_result_root(src_path: str, question_id: str, seq: int) -> str:
    source = Path(src_path)
    if not source.exists():
        return ""
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    target = RESULT_DIR / f"{question_id}_{seq}.jpg"
    shutil.copy2(source, target)
    return f"./result/{target.name}"


def _clear_existing_question_images(question_id: str) -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    for old in RESULT_DIR.glob(f"{question_id}_*.jpg"):
        try:
            old.unlink()
        except OSError:
            pass


def _clear_all_submission_images() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    pattern = re.compile(r"^B\d{4}_\d+\.jpg$", re.IGNORECASE)
    for old in RESULT_DIR.iterdir():
        if old.is_file() and pattern.match(old.name):
            try:
                old.unlink()
            except OSError:
                pass


def _build_answer_content(result) -> str:
    if result and result.clarification_needed and result.clarification_question:
        return result.clarification_question
    if result and result.interpretation and result.interpretation.summary:
        content = result.interpretation.summary
        if result.interpretation.insights:
            content += "\n\n" + "\n".join([f"- {i}" for i in result.interpretation.insights if i])
        if result.interpretation.trends:
            content += "\n\n" + "\n".join([f"- {i}" for i in result.interpretation.trends if i])
        if result.interpretation.comparisons:
            content += "\n\n" + "\n".join([f"- {i}" for i in result.interpretation.comparisons if i])
        return content
    if result and result.error_message:
        return f"抱歉，无法回答该问题：{result.error_message}"
    return "当前库中未检索到满足条件的记录。"


def _process_single_question(
    agent: QueryAgent,
    question_id: str,
    rounds: List[Dict[str, str]],
    run_token: str
) -> Tuple[str, str, str, str]:
    session_id = f"task2_{question_id}_{run_token}"
    answer_items: List[Dict[str, Any]] = []
    sqls: List[str] = []
    all_images: List[str] = []
    chart_types: List[str] = []
    chart_seq = 1

    for round_item in rounds:
        q_text = round_item.get("Q", "").strip()
        if not q_text:
            continue

        try:
            result = agent.process_query(q_text, question_id=question_id, session_id=session_id)
            content = _build_answer_content(result)
            images: List[str] = []

            if result and result.chart_result and result.chart_result.file_path:
                rel = _copy_chart_to_result_root(result.chart_result.file_path, question_id, chart_seq)
                if rel:
                    images.append(rel)
                    all_images.append(rel)
                    chart_types.append(_chart_type_to_cn(getattr(result.chart_result.chart_type, "value", "")))
                    chart_seq += 1

            if result and result.sql:
                sqls.append(result.sql)

            a_obj: Dict[str, Any] = {"content": content}
            if images:
                a_obj["image"] = images
            answer_items.append({"Q": q_text, "A": a_obj})
        except Exception as e:
            answer_items.append({
                "Q": q_text,
                "A": {"content": f"处理失败：{str(e)}"}
            })

    sql_text = "无" if not sqls else ";\n".join(dict.fromkeys(sqls))
    chart_format = _detect_chart_format(chart_types)
    answer_json = json.dumps(answer_items, ensure_ascii=False)
    return sql_text, chart_format, answer_json, ", ".join(all_images) if all_images else ""


def process_task2_questions(input_xlsx: Path, output_xlsx: Path, limit: int = 0) -> None:
    if not input_xlsx.exists():
        raise FileNotFoundError(f"未找到输入文件: {input_xlsx}")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    _clear_all_submission_images()
    output_rows: List[Dict[str, Any]] = []
    run_token = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

    # 图表生成先落在 result/web_charts，再复制到 result/编号_序号.jpg
    agent = QueryAgent(output_dir=str(RESULT_DIR))

    df = pd.read_excel(input_xlsx)
    if limit and limit > 0:
        df = df.head(limit)
    for idx, row in df.iterrows():
        question_id = str(row.get("编号", f"B{idx+1:04d}")).strip()
        raw_question = row.get("问题", "")
        rounds = _parse_question_rounds(raw_question)
        _clear_existing_question_images(question_id)

        sql_text, chart_format, answer_json, _ = _process_single_question(agent, question_id, rounds, run_token)

        output_rows.append({
            "编号": question_id,
            "问题": raw_question if isinstance(raw_question, str) else json.dumps(raw_question, ensure_ascii=False),
            "SQL查询语句": sql_text,
            "图形格式": chart_format,
            "回答": answer_json,
        })

        # 增量保存，避免中断丢失
        pd.DataFrame(output_rows).to_excel(output_xlsx, index=False, engine="openpyxl")

    print(f"完成，共处理 {len(output_rows)} 条任务二问题。")
    print(f"输出文件: {output_xlsx}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="处理附件4问题并生成 result_2.xlsx（附件7表3格式）")
    parser.add_argument("--input", type=str, default="", help="输入xlsx路径，默认自动定位附件4")
    parser.add_argument("--output", type=str, default=str(OUTPUT_XLSX), help="输出xlsx路径")
    parser.add_argument("--limit", type=int, default=0, help="仅处理前N条，0表示全部")
    args = parser.parse_args()

    input_path = Path(args.input) if args.input else _find_task2_input_file()
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    process_task2_questions(input_path, output_path, args.limit)
