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

from app.web.app import app


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_XLSX = PROJECT_ROOT / "result" / "result_3.xlsx"
RESULT_DIR = PROJECT_ROOT / "result"


def _find_task3_input_file() -> Path:
    data_dir = PROJECT_ROOT / "正式数据"
    candidates = sorted(data_dir.glob("附件6*问题汇总*.xlsx"))
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"未找到任务三问题文件，目录: {data_dir}")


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


def _copy_chart_to_result_root(src_path: str, question_id: str, seq: int) -> str:
    source = Path(src_path)
    if not source.exists():
        return ""
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    target = RESULT_DIR / f"{question_id}_{seq}.jpg"
    shutil.copy2(source, target)
    return f"./result/{target.name}"


def _ensure_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _resolve_chart_source(image_path: Any) -> Path:
    raw = str(image_path or "").strip()
    if not raw:
        return Path("")

    # 兼容 ./result/...、.\result\...、/result/...、result/...、绝对路径
    normalized = raw.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/"):
        normalized = normalized[1:]

    path_obj = Path(normalized)
    if path_obj.is_absolute():
        return path_obj
    return PROJECT_ROOT / path_obj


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


def _process_single_question(
    client,
    question_id: str,
    rounds: List[Dict[str, str]],
    run_token: str
) -> Tuple[str, str]:
    session_id = f"task3_{question_id}_{run_token}"
    answer_items: List[Dict[str, Any]] = []
    sqls: List[str] = []
    chart_seq = 1

    for round_item in rounds:
        q_text = round_item.get("Q", "").strip()
        if not q_text:
            continue

        try:
            response = client.post(
                "/api/query",
                json={"question": q_text, "session_id": session_id}
            )
            response_json = response.get_json(silent=True) or {}

            a_obj_raw = response_json.get("A", {}) or {}
            content = (
                a_obj_raw.get("content")
                or response_json.get("error")
                or ("接口返回异常" if response.status_code >= 400 else "")
                or "当前库中未检索到满足条件的记录。"
            )

            images: List[str] = []
            for image_path in _ensure_list(a_obj_raw.get("image", [])):
                source = _resolve_chart_source(image_path)
                rel = _copy_chart_to_result_root(str(source), question_id, chart_seq)
                if rel:
                    images.append(rel)
                    chart_seq += 1

            references: List[Dict[str, str]] = []
            for ref in _ensure_list(a_obj_raw.get("references", [])):
                if not isinstance(ref, dict):
                    continue
                references.append({
                    "paper_path": ref.get("paper_path", "") or "",
                    "text": ref.get("text", "") or "",
                    "paper_image": ref.get("paper_image", "") or "",
                })

            if response_json.get("sql"):
                sqls.append(response_json["sql"])

            a_obj: Dict[str, Any] = {
                "content": content,
                "image": images,
                "references": references,
            }
            answer_items.append({"Q": q_text, "A": a_obj})
        except Exception as e:
            answer_items.append({
                "Q": q_text,
                "A": {
                    "content": f"处理失败：{str(e)}",
                    "image": [],
                    "references": []
                }
            })

    sql_text = "无" if not sqls else ";\n".join(dict.fromkeys(sqls))
    answer_json = json.dumps(answer_items, ensure_ascii=False)
    return sql_text, answer_json


def process_task3_questions(input_xlsx: Path, output_xlsx: Path, limit: int = 0) -> None:
    if not input_xlsx.exists():
        raise FileNotFoundError(f"未找到输入文件: {input_xlsx}")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    _clear_all_submission_images()
    output_rows: List[Dict[str, Any]] = []
    run_token = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

    client = app.test_client()

    df = pd.read_excel(input_xlsx)
    if limit and limit > 0:
        df = df.head(limit)
    for idx, row in df.iterrows():
        question_id = str(row.get("编号", f"B2{idx+1:03d}")).strip()
        raw_question = row.get("问题", "")
        rounds = _parse_question_rounds(raw_question)
        _clear_existing_question_images(question_id)

        sql_text, answer_json = _process_single_question(client, question_id, rounds, run_token)

        output_rows.append({
            "编号": question_id,
            "问题": raw_question if isinstance(raw_question, str) else json.dumps(raw_question, ensure_ascii=False),
            "SQL查询语法": sql_text,
            "回答": answer_json,
        })

        pd.DataFrame(output_rows).to_excel(output_xlsx, index=False, engine="openpyxl")

    print(f"完成，共处理 {len(output_rows)} 条任务三问题。")
    print(f"输出文件: {output_xlsx}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="处理附件6问题并生成 result_3.xlsx（附件7表6格式）")
    parser.add_argument("--input", type=str, default="", help="输入xlsx路径，默认自动定位附件6")
    parser.add_argument("--output", type=str, default=str(OUTPUT_XLSX), help="输出xlsx路径")
    parser.add_argument("--limit", type=int, default=0, help="仅处理前N条，0表示全部")
    args = parser.parse_args()

    input_path = Path(args.input) if args.input else _find_task3_input_file()
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    process_task3_questions(input_path, output_path, args.limit)
