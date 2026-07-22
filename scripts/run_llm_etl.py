import os
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime

from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.services.llm.llm_etl_processor import LLMETLProcessor


def setup_logging():
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
    log_file = log_dir / f"llm_etl_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')}.log"
    
    logger.remove()
    logger.add(
        sys.stdout,
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>"
    )
    logger.add(
        log_file,
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        encoding="utf-8"
    )
    return log_file


def main():
    parser = argparse.ArgumentParser(description="LLM增强版财报ETL处理")
    parser.add_argument("--api-key", type=str, default=None, help="DeepSeek API Key")
    parser.add_argument("--limit", type=int, default=0, help="限制处理的PDF数量（0表示不限制）")
    parser.add_argument("--dry-run", action="store_true", help="只提取数据，不保存到数据库")
    parser.add_argument("--skip-precheck", action="store_true", help="跳过文件名预检查（不推荐）")
    parser.add_argument("--precheck-only", action="store_true", help="仅执行文件名预检查，不运行ETL")
    parser.add_argument("--workers", type=int, default=1, help="并行处理文件数（默认1，建议2-4）")
    
    args = parser.parse_args()
    
    log_file = setup_logging()
    
    logger.info("=" * 60)
    logger.info("LLM增强版财报ETL处理流程启动")
    logger.info("=" * 60)
    logger.info(f"日志文件: {log_file}")
    
    api_key = args.api_key or settings.DEEPSEEK_API_KEY
    if not api_key:
        logger.error("未配置DeepSeek API Key!")
        logger.error("请通过以下方式之一提供API Key:")
        logger.error("  1. 命令行参数: --api-key YOUR_API_KEY")
        logger.error("  2. 环境变量: DEEPSEEK_API_KEY=YOUR_API_KEY")
        logger.error("  3. 在 .env 文件中设置 DEEPSEEK_API_KEY")
        return
    
    pdf_directory = settings.PDF_DIRECTORY
    if not pdf_directory.exists():
        logger.error(f"PDF目录不存在: {pdf_directory}")
        return
    
    limit = args.limit if args.limit > 0 else None
    workers = max(1, min(int(args.workers or 1), 6))
    if workers != args.workers:
        logger.warning(f"--workers={args.workers} 超出安全范围，已自动调整为 {workers}")
    
    processor = LLMETLProcessor(api_key=api_key)

    if not args.skip_precheck or args.precheck_only:
        if not hasattr(processor, "precheck_filename_parsing"):
            logger.warning(
                "当前LLMETLProcessor缺少 precheck_filename_parsing 方法，"
                "检测到脚本版本不一致。请同步 app/services/llm/llm_etl_processor.py"
            )
            if args.precheck_only:
                logger.error("precheck-only 模式无法执行：缺少预检查方法。")
                return
        else:
            logger.info("执行文件名预检查...")
            precheck = processor.precheck_filename_parsing(
                str(pdf_directory),
                limit=limit
            )
            unresolved_count = len(precheck["unresolved"])
            logger.info(
                f"预检查结果: total={precheck['total']}, "
                f"resolved={precheck['resolved']}, unresolved={unresolved_count}"
            )
            if unresolved_count > 0:
                preview = precheck["unresolved"][:20]
                for path in preview:
                    logger.warning(f"未解析: {path}")
                if unresolved_count > 20:
                    logger.warning(f"... 其余 {unresolved_count - 20} 个未展示")
                logger.error("存在未解析文件，已终止ETL。请先修复解析规则或确认输入目录。")
                return
            if args.precheck_only:
                logger.info("precheck-only模式：预检查通过，未执行ETL")
                return
    
    start_time = time.time()
    
    all_data = processor.process_directory(
        str(pdf_directory),
        limit=limit,
        max_workers=workers
    )
    
    elapsed = time.time() - start_time
    
    total_records = sum(len(records) for records in all_data.values())
    
    logger.info("=" * 60)
    logger.info("处理完成统计")
    logger.info("=" * 60)
    
    for table_type, records in all_data.items():
        logger.info(f"{table_type}: {len(records)} 条记录")
    
    logger.info(f"总记录数: {total_records}")
    logger.info(f"总耗时: {elapsed:.1f} 秒")
    
    if not args.dry_run and total_records > 0:
        logger.info("保存数据到数据库...")
        processor.save_to_database(all_data)
        logger.info("数据保存完成")
    elif args.dry_run:
        logger.info("Dry-run模式：跳过数据库保存")
    
    log_output_dir = Path(__file__).parent.parent / "logs"
    processor.export_logs(str(log_output_dir))
    
    logger.info("=" * 60)
    logger.info("ETL流程结束")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
