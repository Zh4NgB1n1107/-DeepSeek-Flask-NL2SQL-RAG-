import argparse
import sys
from pathlib import Path

from loguru import logger

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.services.llm.llm_etl_processor import LLMETLProcessor


def main() -> None:
    parser = argparse.ArgumentParser(description="预检查PDF文件名解析能力（不跑全文ETL）")
    parser.add_argument("--directory", type=str, default=str(settings.PDF_DIRECTORY), help="PDF目录")
    parser.add_argument("--limit", type=int, default=0, help="仅检查前N个PDF，0表示全部")
    parser.add_argument("--dump", type=str, default="", help="将无法解析列表输出到文件")
    args = parser.parse_args()

    processor = LLMETLProcessor(api_key=settings.DEEPSEEK_API_KEY)
    result = processor.precheck_filename_parsing(
        directory=args.directory,
        limit=(args.limit if args.limit > 0 else None)
    )

    unresolved = result["unresolved"]
    logger.info(
        f"文件名预检查完成: total={result['total']}, resolved={result['resolved']}, "
        f"unresolved={len(unresolved)}"
    )

    if unresolved:
        logger.warning("以下文件名无法解析出股票代码/期次（展示前30条）:")
        for path in unresolved[:30]:
            logger.warning(path)
        if len(unresolved) > 30:
            logger.warning(f"... 其余 {len(unresolved) - 30} 条未展示")

    if args.dump:
        out = Path(args.dump)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(unresolved), encoding="utf-8")
        logger.info(f"无法解析文件已输出: {out}")

    if unresolved:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

