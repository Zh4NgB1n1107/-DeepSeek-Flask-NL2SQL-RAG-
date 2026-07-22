import argparse
import subprocess
import sys
from pathlib import Path
from datetime import datetime


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = PROJECT_ROOT / "logs"


def _run_cmd(cmd: list[str]) -> int:
    print(f"[RUN] {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=PROJECT_ROOT)
    return proc.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description="一键生成任务二/任务三提交文件")
    parser.add_argument("--limit2", type=int, default=0, help="任务二仅处理前N条，0为全部")
    parser.add_argument("--limit3", type=int, default=0, help="任务三仅处理前N条，0为全部")
    args = parser.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print(f"开始执行提交产物生成，时间戳: {ts}")

    cmd2 = [
        sys.executable, "scripts/process_task2_questions.py",
        "--output", "result/result_2.xlsx",
    ]
    if args.limit2 > 0:
        cmd2.extend(["--limit", str(args.limit2)])

    cmd3 = [
        sys.executable, "scripts/process_task3_questions.py",
        "--output", "result/result_3.xlsx",
    ]
    if args.limit3 > 0:
        cmd3.extend(["--limit", str(args.limit3)])

    rc2 = _run_cmd(cmd2)
    rc3 = _run_cmd(cmd3)

    print("\n执行完成：")
    print(f"- 任务二返回码: {rc2}")
    print(f"- 任务三返回码: {rc3}")
    print(f"- 任务二文件: {PROJECT_ROOT / 'result' / 'result_2.xlsx'}")
    print(f"- 任务三文件: {PROJECT_ROOT / 'result' / 'result_3.xlsx'}")

    if rc2 != 0 or rc3 != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
