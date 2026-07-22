import os
import re
import requests
from typing import List, Dict, Any, Optional
from pathlib import Path
from dataclasses import dataclass

from loguru import logger
from dotenv import load_dotenv

from .document_processor import DocumentProcessor, Document, SearchResult
from .vector_store import VectorStore

# 加载环境变量
load_dotenv()


@dataclass
class RAGResult:
    answer: str
    sources: List[Dict[str, Any]]
    confidence: float
    reasoning: str


class RAGService:
    def __init__(self, store_path: str = "data/knowledge_base"):
        self.doc_processor = DocumentProcessor()
        self.vector_store = VectorStore(store_path)
        self.reports_dir = Path("正式数据")

        # LLM配置
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

    def build_knowledge_base(self, pdf_directory: str = None):
        if pdf_directory:
            self.reports_dir = Path(pdf_directory)

        if not self.reports_dir.exists():
            logger.warning(f"报告目录不存在: {self.reports_dir}")
            return

        pdf_files = list(self.reports_dir.rglob("*.pdf"))
        logger.info(f"找到 {len(pdf_files)} 个PDF文件")

        all_documents = []
        for pdf_file in pdf_files:
            docs = self.doc_processor.process_pdf(str(pdf_file))
            all_documents.extend(docs)

        if all_documents:
            self.vector_store.add_documents(all_documents)
            logger.info(f"知识库构建完成: {len(all_documents)} 个文档块")

    def search(self, query: str, top_k: int = 5) -> List[SearchResult]:
        return self.vector_store.search(query, top_k)

    def search_by_company(self, company: str, top_k: int = 5) -> List[SearchResult]:
        return self.vector_store.search_by_metadata({"company": company}, top_k)

    def search_by_year(self, year: str, top_k: int = 5) -> List[SearchResult]:
        return self.vector_store.search_by_metadata({"year": year}, top_k)

    def _extract_chart_reference(self, text: str) -> str:
        """从文本中提取图表引用（通用模式）"""
        patterns = [
            r'(图表\s*\d+[：:][^\n]{0,80})',
            r'(图\s*\d+[：:][^\n]{0,80})',
            r'(表\s*\d+[：:][^\n]{0,80})',
            r'(Figure\s*\d+[：:][^\n]{0,80})',
            r'(Table\s*\d+[：:][^\n]{0,80})',
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()
        return ""

    def query_with_context(self, query: str, context: Dict = None) -> RAGResult:
        results = self.search(query, top_k=15)

        if not results:
            return RAGResult(
                answer="未找到相关信息。",
                sources=[],
                confidence=0.0,
                reasoning="知识库中没有匹配的文档。"
            )

        relevant_content = []
        sources = []

        for result in results:
            relevant_content.append(result.doc.content)

            # 提取图表引用
            chart_ref = self._extract_chart_reference(result.doc.content)
            if not chart_ref:
                chart_ref = self._extract_chart_reference(result.highlight)

            sources.append({
                "source": result.doc.source,
                "highlight": result.highlight,
                "score": result.score,
                "metadata": result.doc.metadata,
                "chart_name": chart_ref
            })

        answer = self._synthesize_answer(query, relevant_content)

        confidence = sum(r.score for r in results) / len(results) if results else 0.0

        return RAGResult(
            answer=answer,
            sources=sources,
            confidence=confidence,
            reasoning=f"基于 {len(results)} 个相关文档片段生成回答。"
        )

    def _synthesize_answer(self, query: str, contents: List[str]) -> str:
        """综合检索内容生成答案"""
        if not contents:
            return "未找到相关研报信息。"

        combined = "\n\n".join(contents[:10])

        # 优先使用LLM生成答案（如果API可用）
        if self.api_key:
            llm_answer = self._llm_synthesize(query, combined)
            if llm_answer:
                return llm_answer

        # 回退到规则提取
        # 尝试提取结构化数据（表格等）
        table_answer = self._extract_structured_data(query, combined)
        if table_answer:
            return table_answer

        # 提取关键信息
        key_info = self._extract_key_information(query, combined)

        # 构建结构化答案
        structured_answer = self._structure_answer(query, key_info, combined)

        return structured_answer

    def _llm_synthesize(self, query: str, context: str) -> Optional[str]:
        """使用LLM综合检索内容生成答案"""
        try:
            prompt = f"""基于以下研报内容，回答用户问题。

【研报内容】
{context[:8000]}

【用户问题】
{query}

【回答要求】
1. 直接回答问题，不要说"根据研报内容"等开场白
2. 如果涉及列表或表格数据，使用Markdown表格格式展示
3. 如果信息不足，如实说明
4. 保持简洁，突出关键信息"""

            response = requests.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 2000,
                    "temperature": 0.3
                },
                timeout=30
            )

            if response.status_code == 200:
                result = response.json()
                answer = result.get("choices", [{}])[0].get("message", {}).get("content", "")
                if answer:
                    return answer
        except Exception as e:
            logger.warning(f"LLM综合答案失败: {e}")

        return None

    def _extract_structured_data(self, query: str, text: str) -> str:
        """通用的结构化数据提取（表格、列表等）"""
        # 检测是否是列表类查询
        if not any(kw in query for kw in ['有哪些', '哪些', '列表', '包括']):
            return None

        # 通用表格模式：序号 + 实体名 + 产品/项目名
        # 匹配如: "1 XX公司/药业/制药 产品名"
        table_pattern = r'(\d+)\s+(\S+(?:公司|药业|制药|医药|集团))\s+(\S+(?:颗粒|片|胶囊|丸|注射液|口服液))'
        matches = re.findall(table_pattern, text)

        if matches and len(matches) >= 2:
            # 去重并排序
            seen = set()
            unique_matches = []
            for m in matches:
                key = (m[1], m[2])  # 公司+产品作为唯一键
                if key not in seen:
                    seen.add(key)
                    unique_matches.append(m)

            unique_matches.sort(key=lambda x: int(x[0]))

            # 构建表格
            parts = ["根据研报信息：\n"]
            parts.append("| 序号 | 公司 | 产品名称 |")
            parts.append("|------|------|----------|")

            for i, (seq, company, product) in enumerate(unique_matches[:15], 1):
                parts.append(f"| {seq} | {company} | {product} |")

            parts.append("\n数据来源：研报")
            return "\n".join(parts)

        return None

    def _extract_key_information(self, query: str, text: str) -> Dict[str, Any]:
        """提取关键信息（数字、日期、实体等）"""
        info = {
            "numbers": [],
            "dates": [],
            "entities": [],
            "keywords": []
        }

        # 数字模式
        number_patterns = [
            r'(\d+\.?\d*\s*[亿万]元)',
            r'(\d+\.?\d*%)',
            r'(\d+\.?\d*\s*个)',
            r'(\d+\.?\d*\s*种)',
            r'(\d+\.?\d*\s*款)',
        ]

        for pattern in number_patterns:
            matches = re.findall(pattern, text)
            info["numbers"].extend(matches)

        # 日期模式
        date_patterns = [
            r'(\d{4}年\d{1,2}月)',
            r'(\d{4}年)',
            r'(\d{4}Q\d)',
        ]

        for pattern in date_patterns:
            matches = re.findall(pattern, text)
            info["dates"].extend(matches)

        # 实体模式（通用）
        entity_patterns = [
            r'([^\s]{2,10}(?:公司|企业|集团|药业|医药))',
            r'([^\s]{2,10}(?:产品|药物|药品))',
        ]

        for pattern in entity_patterns:
            matches = re.findall(pattern, text)
            info["entities"].extend(matches[:5])

        # 查询关键词
        query_keywords = re.findall(r'[\u4e00-\u9fa5]{2,4}', query)
        info["keywords"] = list(set(query_keywords))

        return info

    def _structure_answer(self, query: str, key_info: Dict, text: str) -> str:
        """构建结构化答案"""
        parts = []

        relevant_sentences = self._extract_relevant_sentences(query, text)

        if relevant_sentences:
            parts.append("根据研报信息：")
            for i, sentence in enumerate(relevant_sentences[:3], 1):
                parts.append(f"{i}. {sentence}")

        if key_info['numbers']:
            numbers_str = ', '.join(key_info['numbers'][:5])
            parts.append(f"\n关键数据：{numbers_str}")

        if key_info['dates']:
            dates_str = ', '.join(set(key_info['dates'][:3]))
            parts.append(f"时间范围：{dates_str}")

        if not parts:
            sentences = text.split("。")[:3]
            parts.append("根据研报信息：")
            for sentence in sentences:
                if len(sentence.strip()) > 10:
                    parts.append(sentence.strip())

        return "\n".join(parts)

    def _extract_relevant_sentences(self, query: str, text: str) -> List[str]:
        """提取与查询相关的句子"""
        sentences = text.replace("\n", " ").split("。")

        query_keywords = set(re.findall(r'[\u4e00-\u9fa5]{2,4}', query))

        scored_sentences = []
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < 10:
                continue

            score = 0
            for keyword in query_keywords:
                if keyword in sentence:
                    score += 1

            if score > 0:
                scored_sentences.append((sentence, score))

        scored_sentences.sort(key=lambda x: x[1], reverse=True)

        return [s[0] for s in scored_sentences[:5]]

    def get_references(self, query: str) -> List[Dict[str, Any]]:
        """获取符合竞赛格式的引用列表"""
        results = self.search(query, top_k=3)

        references = []
        for result in results:
            # 提取图表引用
            chart_ref = self._extract_chart_reference(result.doc.content)
            if not chart_ref:
                chart_ref = self._extract_chart_reference(result.highlight)

            # 格式化路径
            source_path = result.doc.source or ""
            if source_path and not source_path.startswith("./"):
                if "附件5" in source_path or "研报" in source_path:
                    source_path = "./" + source_path.replace("\\", "/")
                else:
                    source_path = f"./附件5：研报数据/{source_path}"

            references.append({
                "paper_path": source_path,
                "text": result.highlight[:300] if result.highlight else "",
                "paper_image": chart_ref
            })

        return references
