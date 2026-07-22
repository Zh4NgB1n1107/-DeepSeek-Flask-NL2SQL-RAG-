import os
import json
import pickle
import hashlib
from typing import List, Dict, Any, Optional
from pathlib import Path
from dataclasses import asdict
import re

from loguru import logger

from .document_processor import Document, SearchResult


class VectorStore:
    def __init__(self, store_path: str = "data/vector_store"):
        self.store_path = Path(store_path)
        self.store_path.mkdir(parents=True, exist_ok=True)

        self.documents: List[Document] = []
        self.embeddings: List[List[float]] = []
        self.index = None

        # 尝试加载embedding模型
        self.embedding_model = None
        self._init_embedding_model()

        self._load_store()

    def _init_embedding_model(self):
        """尝试初始化embedding模型"""
        # 优先使用sentence-transformers
        try:
            from sentence_transformers import SentenceTransformer
            self.embedding_model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
            logger.info("使用sentence-transformers进行语义embedding")
            return
        except ImportError:
            logger.debug("sentence-transformers未安装")
        except Exception as e:
            logger.warning(f"加载sentence-transformers失败: {e}")

        # 尝试使用DeepSeek API embedding
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        if api_key:
            self.embedding_model = "deepseek_api"
            logger.info("使用DeepSeek API进行embedding")
            return

        # 回退到关键词搜索
        logger.warning("无embedding模型可用，使用关键词搜索")
        self.embedding_model = None

    def _load_store(self):
        index_file = self.store_path / "index.pkl"
        if index_file.exists():
            try:
                with open(index_file, 'rb') as f:
                    data = pickle.load(f)
                    self.documents = data.get('documents', [])
                    self.embeddings = data.get('embeddings', [])
                logger.info(f"加载向量存储: {len(self.documents)} 个文档")
            except Exception as e:
                logger.error(f"加载向量存储失败: {e}")

    def _save_store(self):
        index_file = self.store_path / "index.pkl"
        try:
            with open(index_file, 'wb') as f:
                pickle.dump({
                    'documents': self.documents,
                    'embeddings': self.embeddings
                }, f)
            logger.info(f"保存向量存储: {len(self.documents)} 个文档")
        except Exception as e:
            logger.error(f"保存向量存储失败: {e}")

    def add_documents(self, documents: List[Document], embeddings: List[List[float]] = None):
        if embeddings is None:
            embeddings = [self._embed(doc.content) for doc in documents]

        self.documents.extend(documents)
        self.embeddings.extend(embeddings)
        self._save_store()

    def _embed(self, text: str) -> List[float]:
        """生成文本embedding"""
        if self.embedding_model is None:
            return self._simple_embed(text)

        if isinstance(self.embedding_model, str) and self.embedding_model == "deepseek_api":
            return self._api_embed(text)

        # sentence-transformers
        try:
            embedding = self.embedding_model.encode(text, convert_to_numpy=True)
            return embedding.tolist()
        except Exception as e:
            logger.warning(f"Embedding失败: {e}")
            return self._simple_embed(text)

    def _api_embed(self, text: str) -> List[float]:
        """使用API生成embedding（简化版，实际可调用DeepSeek embedding API）"""
        # DeepSeek目前没有公开embedding API，回退到简单方法
        return self._simple_embed(text)

    def _simple_embed(self, text: str) -> List[float]:
        """基于TF-IDF思想的简单embedding（比MD5更有语义意义）"""
        # 提取中文词组
        words = re.findall(r'[一-龥]{2,4}', text)

        # 构建词频向量
        word_freq = {}
        for word in words:
            word_freq[word] = word_freq.get(word, 0) + 1

        # 使用固定的hash映射到向量空间
        embedding = [0.0] * 256
        for word, freq in word_freq.items():
            # 使用word的hash确定位置
            h = int(hashlib.md5(word.encode()).hexdigest(), 16)
            positions = [h % 256, (h >> 8) % 256, (h >> 16) % 256]
            for pos in positions:
                embedding[pos] += freq * 0.1

        # 归一化
        norm = sum(x * x for x in embedding) ** 0.5
        if norm > 0:
            embedding = [x / norm for x in embedding]

        return embedding

    def search(self, query: str, top_k: int = 5) -> List[SearchResult]:
        """混合搜索：关键词搜索 + 向量搜索"""
        if not self.documents:
            return []

        # 关键词搜索（主要依赖）
        keyword_results = self._keyword_search(query, top_k * 3)

        # 向量搜索（辅助）
        query_embedding = self._embed(query)

        scores = []
        for i, doc_embedding in enumerate(self.embeddings):
            score = self._cosine_similarity(query_embedding, doc_embedding)
            scores.append((i, score))

        scores.sort(key=lambda x: x[1], reverse=True)

        vector_results = []
        for i, score in scores[:top_k * 2]:
            doc = self.documents[i]
            highlight = self._get_highlight(doc.content, query)
            vector_results.append(SearchResult(
                doc=doc,
                score=score,
                highlight=highlight
            ))

        # 合并结果，关键词搜索优先
        combined = {}
        for r in keyword_results:
            key = r.doc.doc_id
            if key not in combined or r.score > combined[key].score:
                combined[key] = r

        for r in vector_results:
            key = r.doc.doc_id
            if key not in combined:
                combined[key] = r
            else:
                # 融合分数
                combined[key].score = combined[key].score * 0.7 + r.score * 0.3

        results = sorted(combined.values(), key=lambda x: x.score, reverse=True)[:top_k]

        return results

    def _keyword_search(self, query: str, top_k: int = 10) -> List[SearchResult]:
        """增强的关键词搜索"""
        # 从查询中提取关键词（2-4字的中文词组）
        keywords = []
        for length in [4, 3, 2]:
            for i in range(0, len(query) - length + 1):
                word = query[i:i+length]
                if re.match(r'^[一-龥]+$', word):  # 纯中文
                    keywords.append(word)

        keywords = list(set(keywords))

        # 提取公司名、药品名等实体
        entity_patterns = [
            r'([一-龥]{2,4}(?:药业|制药|医药|集团|股份))',
            r'([一-龥]{2,6}(?:片|胶囊|颗粒|丸|散|膏|口服液))',
        ]
        for pattern in entity_patterns:
            matches = re.findall(pattern, query)
            keywords.extend(matches)

        keywords = list(set(keywords))

        scores = []
        for i, doc in enumerate(self.documents):
            score = 0
            matched_keywords = set()

            for kw in keywords:
                # 内容匹配
                if kw in doc.content:
                    count = min(doc.content.count(kw), 10)  # 限制最大计数
                    score += count * 2
                    matched_keywords.add(kw)

                # 文件名匹配（更高权重）
                if kw in doc.source:
                    score += 15
                    matched_keywords.add(kw)

            # 匹配多个关键词时给予奖励
            if len(matched_keywords) >= 4:
                score *= 2.0
            elif len(matched_keywords) >= 3:
                score *= 1.5
            elif len(matched_keywords) >= 2:
                score *= 1.2

            if score > 0:
                highlight = self._get_highlight(doc.content, query)
                scores.append(SearchResult(
                    doc=doc,
                    score=score / 10.0,
                    highlight=highlight
                ))

        scores.sort(key=lambda x: x.score, reverse=True)
        return scores[:top_k]

    def _cosine_similarity(self, a: List[float], b: List[float]) -> float:
        if len(a) != len(b):
            return 0.0

        dot_product = sum(x * y for x, y in zip(a, b))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(x * x for x in b) ** 0.5

        if norm_a == 0 or norm_b == 0:
            return 0.0

        return dot_product / (norm_a * norm_b)

    def _get_highlight(self, content: str, query: str) -> str:
        """提取包含查询关键词的文本片段"""
        # 提取查询中的关键词
        keywords = re.findall(r'[一-龥]{2,4}', query)

        # 查找最佳匹配位置
        best_pos = -1
        best_score = 0

        for i in range(0, len(content) - 100, 50):
            window = content[i:i+300]
            score = sum(1 for kw in keywords if kw in window)
            if score > best_score:
                best_score = score
                best_pos = i

        if best_pos >= 0:
            start = max(0, best_pos - 50)
            end = min(len(content), best_pos + 350)
            return content[start:end]

        # 回退：查找第一个关键词
        for word in keywords:
            if len(word) >= 2:
                idx = content.find(word)
                if idx != -1:
                    start = max(0, idx - 100)
                    end = min(len(content), idx + len(word) + 200)
                    return content[start:end]

        return content[:300] + "..." if len(content) > 300 else content

    def search_by_metadata(self, metadata_filter: Dict[str, Any], top_k: int = 10) -> List[SearchResult]:
        results = []
        for i, doc in enumerate(self.documents):
            match = True
            for key, value in metadata_filter.items():
                if doc.metadata.get(key) != value:
                    match = False
                    break

            if match:
                results.append(SearchResult(
                    doc=doc,
                    score=1.0,
                    highlight=doc.content[:100]
                ))

                if len(results) >= top_k:
                    break

        return results

    def clear(self):
        self.documents = []
        self.embeddings = []
        self._save_store()
