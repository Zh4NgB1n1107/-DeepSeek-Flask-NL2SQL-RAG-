import re
from enum import Enum
from dataclasses import dataclass
from typing import List, Optional


class IntentType(Enum):
    BASIC_QUERY = "basic_query"
    TREND_ANALYSIS = "trend_analysis"
    RANKING_STAT = "ranking_stat"
    COMPARISON = "comparison"
    AGGREGATION = "aggregation"
    FOLLOW_UP = "follow_up"
    UNKNOWN = "unknown"


@dataclass
class IntentResult:
    intent_type: IntentType
    confidence: float
    keywords: List[str]
    sub_intents: List[str]
    needs_clarification: bool = False
    clarification_question: Optional[str] = None


class IntentRecognizer:
    def __init__(self):
        self.trend_keywords = ["趋势", "变化", "增长", "下降", "走势", "历年", "年度", "逐年", "可视化", "绘图", "画图"]
        self.ranking_keywords = ["排名", "top", "最大", "最小", "最高", "最低", "排行"]
        self.comparison_keywords = ["对比", "比较", "相比", "区别", "差异", "哪个", "哪家"]
        self.aggregation_keywords = ["平均", "均值", "平均值", "总计", "合计", "总和", "总数", "多少家"]
    
    def recognize(self, query: str) -> IntentResult:
        query_lower = query.lower()
        
        if any(kw in query_lower for kw in self.trend_keywords):
            return IntentResult(
                intent_type=IntentType.TREND_ANALYSIS,
                confidence=0.8,
                keywords=[kw for kw in self.trend_keywords if kw in query_lower],
                sub_intents=[]
            )
        
        if any(kw in query_lower for kw in self.ranking_keywords) or re.search(r'前\s*\d+', query_lower):
            return IntentResult(
                intent_type=IntentType.RANKING_STAT,
                confidence=0.8,
                keywords=[kw for kw in self.ranking_keywords if kw in query_lower],
                sub_intents=[]
            )
        
        if any(kw in query_lower for kw in self.comparison_keywords):
            return IntentResult(
                intent_type=IntentType.COMPARISON,
                confidence=0.8,
                keywords=[kw for kw in self.comparison_keywords if kw in query_lower],
                sub_intents=[]
            )
        
        if any(kw in query_lower for kw in self.aggregation_keywords):
            return IntentResult(
                intent_type=IntentType.AGGREGATION,
                confidence=0.8,
                keywords=[kw for kw in self.aggregation_keywords if kw in query_lower],
                sub_intents=[]
            )
        
        return IntentResult(
            intent_type=IntentType.BASIC_QUERY,
            confidence=0.9,
            keywords=[],
            sub_intents=[]
        )
