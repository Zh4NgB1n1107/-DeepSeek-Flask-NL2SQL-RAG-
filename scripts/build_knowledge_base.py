import sys
sys.path.insert(0, '.')
import os
from pathlib import Path
from loguru import logger
from app.services.rag.rag_service import RAGService

def build_knowledge_base():
    print("=" * 60)
    print("构建研报知识库")
    print("=" * 60)
    
    rag_service = RAGService(store_path="data/knowledge_base")
    
    industry_reports_dir = Path("正式数据/附件5：研报数据/行业研报")
    stock_reports_dir = Path("正式数据/附件5：研报数据/个股研报")
    
    print(f"\n行业研报目录: {industry_reports_dir}")
    print(f"个股研报目录: {stock_reports_dir}")
    
    if not industry_reports_dir.exists():
        print(f"错误: 行业研报目录不存在")
        return
    
    if not stock_reports_dir.exists():
        print(f"错误: 个股研报目录不存在")
        return
    
    print("\n开始构建知识库...")
    print("\n第一步: 处理行业研报")
    rag_service.build_knowledge_base(str(industry_reports_dir))
    
    print("\n第二步: 处理个股研报")
    rag_service.build_knowledge_base(str(stock_reports_dir))
    
    print("\n" + "=" * 60)
    print("知识库构建完成！")
    print(f"向量存储位置: {rag_service.vector_store.store_path}")
    print(f"文档块数量: {len(rag_service.vector_store.documents)}")
    print("=" * 60)

if __name__ == "__main__":
    build_knowledge_base()
