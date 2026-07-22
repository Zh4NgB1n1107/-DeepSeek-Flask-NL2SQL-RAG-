import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from datetime import datetime

from loguru import logger

from .cross_validator import CrossValidator, ValidationResult


@dataclass
class Reference:
    ref_type: str
    source: str
    excerpt: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EvidenceChain:
    query: str
    sql: str
    data: Any
    reasoning_steps: List[str] = field(default_factory=list)
    references: List[Reference] = field(default_factory=list)
    validation_result: Optional[ValidationResult] = None


@dataclass
class AttributionResult:
    answer: str
    references: List[Reference]
    evidence_chain: EvidenceChain
    confidence: float
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


class AttributionService:
    def __init__(self):
        self.cross_validator = CrossValidator()

    def analyze(self, query: str, data: Any, rag_result: Optional[Dict] = None) -> str:
        result = self.create_attribution(
            query=query,
            sql="",
            data=data,
            rag_result=rag_result or {},
            reasoning_steps=["提取结构化数据", "结合上下文归纳原因"]
        )
        return result.answer
    
    def create_attribution(
        self,
        query: str,
        sql: str,
        data: Any,
        rag_result: Dict = None,
        reasoning_steps: List[str] = None
    ) -> AttributionResult:
        references = []
        
        if sql:
            references.append(Reference(
                ref_type="sql",
                source="数据库",
                excerpt=sql,
                metadata={"query_type": "structured_query"}
            ))
        
        if rag_result and rag_result.get("sources"):
            for source in rag_result["sources"]:
                references.append(Reference(
                    ref_type="document",
                    source=source.get("source", "未知来源"),
                    excerpt=source.get("highlight", ""),
                    metadata=source.get("metadata", {})
                ))
        
        validation_result = None
        if data and rag_result:
            validation_result = self.cross_validator.validate(
                {"data": data},
                rag_result
            )
        
        evidence_chain = EvidenceChain(
            query=query,
            sql=sql,
            data=data,
            reasoning_steps=reasoning_steps or [],
            references=references,
            validation_result=validation_result
        )
        
        answer = self._generate_answer(data, rag_result, reasoning_steps)
        
        confidence = self._calculate_confidence(data, rag_result, validation_result)
        
        return AttributionResult(
            answer=answer,
            references=references,
            evidence_chain=evidence_chain,
            confidence=confidence
        )
    
    def _generate_answer(self, data: Any, rag_result: Dict, reasoning_steps: List[str]) -> str:
        parts = []
        
        if data:
            if isinstance(data, list) and len(data) > 0:
                if len(data) == 1:
                    record = data[0]
                    company = record.get("stock_abbr", "公司")
                    period = record.get("report_period", "")
                    value = self._extract_main_value(record)
                    parts.append(f"{company}{period}的数据为{value}。")
                else:
                    parts.append(f"查询到{len(data)}条相关记录。")
            elif isinstance(data, dict):
                if "interpretation" in data:
                    parts.append(data["interpretation"])
        
        if rag_result and rag_result.get("answer"):
            parts.append(f"研报信息：{rag_result['answer']}")
        
        if reasoning_steps:
            parts.append("推理过程：" + " → ".join(reasoning_steps))
        
        return "\n".join(parts) if parts else "无法生成回答。"
    
    def _extract_main_value(self, record: Dict) -> str:
        for key in ["total_profit", "net_profit_10k_yuan", "total_operating_revenue", "roe", "eps"]:
            if key in record and record[key] is not None:
                value = record[key]
                if key == "roe":
                    return f"{value}%"
                else:
                    if isinstance(value, (int, float)):
                        if value > 100000:
                            return f"{value/10000:.2f}亿元"
                        else:
                            return f"{value:.2f}万元"
        return "数据"
    
    def _calculate_confidence(self, data: Any, rag_result: Dict, validation: ValidationResult) -> float:
        confidence = 0.5
        
        if data:
            confidence += 0.2
        
        if rag_result and rag_result.get("answer"):
            confidence += 0.1
        
        if validation:
            if validation.is_consistent:
                confidence += 0.2
            else:
                confidence -= 0.1
        
        return min(max(confidence, 0.0), 1.0)
    
    def format_references(self, references: List[Reference]) -> List[Dict]:
        formatted = []
        for i, ref in enumerate(references, 1):
            formatted.append({
                "id": i,
                "type": ref.ref_type,
                "source": ref.source,
                "excerpt": ref.excerpt[:200] + "..." if len(ref.excerpt) > 200 else ref.excerpt,
                "metadata": ref.metadata
            })
        return formatted
    
    def to_json(self, result: AttributionResult) -> str:
        return json.dumps({
            "answer": result.answer,
            "references": self.format_references(result.references),
            "evidence_chain": {
                "query": result.evidence_chain.query,
                "sql": result.evidence_chain.sql,
                "reasoning_steps": result.evidence_chain.reasoning_steps,
                "validation": {
                    "is_consistent": result.evidence_chain.validation_result.is_consistent if result.evidence_chain.validation_result else None,
                    "explanation": result.evidence_chain.validation_result.explanation if result.evidence_chain.validation_result else None
                }
            },
            "confidence": result.confidence,
            "created_at": result.created_at
        }, ensure_ascii=False, indent=2)
