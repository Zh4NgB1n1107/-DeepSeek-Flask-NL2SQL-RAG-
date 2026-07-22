import re
from typing import Dict, List, Tuple
from dataclasses import dataclass
from enum import Enum


class QueryIntent(Enum):
    FINANCIAL_REPORT = "financial_report"
    RESEARCH_REPORT = "research_report"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


@dataclass
class IntentResult:
    intent: QueryIntent
    confidence: float
    reasoning: str
    suggested_sources: List[str]


class IntentClassifier:
    def __init__(self):
        self.financial_keywords = [
            "利润", "营收", "收入", "净利润", "毛利润", "营业利润",
            "资产", "负债", "现金流", "净资产", "总资产",
            "毛利率", "净利率", "ROE", "ROA", "收益率",
            "每股收益", "EPS", "市盈率", "PE", "市净率", "PB",
            "同比增长", "环比增长", "年同比", "季度",
            "年报", "季报", "半年报", "财报",
            "财务指标", "业绩", "盈利", "亏损",
            "销售", "成本", "费用", "研发投入",
            "存货", "应收账款", "应付账款",
            "资产负债率", "流动比率", "速动比率",
            "分红", "股息", "派息",
            "营业收入", "营业成本", "销售费用", "管理费用",
            "扣非", "归母", "少数股东",
            "多少", "排名", "top", "前几",
            "对比", "比较", "差异",
            "营业总收入", "经营性现金流", "投资性现金流",
            "未分配利润", "货币资金", "存货周转率",
            "销售费用率", "研发费用占比", "净资产收益率",
            "营业总成本", "复合增长率", "均值",
            "偿债能力", "净利润比值", "利润总额",
            "业绩预告", "亏钱", "亿元"
        ]
        
        self.research_keywords = [
            "研报", "研究报告", "分析报告",
            "行业趋势", "行业前景", "行业发展",
            "投资建议", "投资机会", "投资价值",
            "评级", "买入", "卖出", "持有", "强烈推荐",
            "政策影响", "政策分析", "监管政策",
            "竞争格局", "市场份额", "行业地位",
            "创新药", "ADC", "GLP-1", "双抗",
            "医保目录", "集采", "带量采购",
            "出海", "国际化", "海外市场",
            "AI医疗", "脑机接口", "基因测序",
            "中药现代化", "中医药发展",
            "估值", "目标价", "市值",
            "催化剂", "临床数据", "管线",
            "BD交易", "授权", "合作",
            "前景", "展望", "预期",
            "看好", "推荐", "关注",
            "赛道", "主线", "逻辑",
            "中药集采扩围", "审批提速", "创新管线",
            "成长空间", "分红潜力", "战略投资",
            "项目布局", "营销活动", "市场竞争",
            "客户结构", "销售模式", "融资环境",
            "原材料降价", "产品提价", "新品上市",
            "市场拓展", "理财产品", "子公司",
            "种植基地", "供应链", "订单农业",
            "大健康产品", "研发投入结构", "新品上市周期"
        ]
        
        self.stock_patterns = [
            r'[0-9]{6}',
            r'[^\s]+股份',
            r'[^\s]+药业',
            r'[^\s]+医药',
            r'[^\s]+生物',
            r'[^\s]+医疗',
        ]
        
        self.question_type_keywords = {
            "归因分析": ["原因", "为什么", "分析", "解释", "驱动因素", "核心原因"],
            "多意图": ["和", "以及", "同时", "对比", "趋势"],
            "开放性问题": ["如何", "怎样", "哪些", "影响", "关联", "差异"],
            "意图模糊": ["是否", "可靠", "确定", "依据"]
        }
    
    def classify(self, question: str) -> IntentResult:
        question_lower = question.lower()
        
        financial_score = 0
        research_score = 0
        
        for kw in self.financial_keywords:
            if kw.lower() in question_lower:
                financial_score += 1
        
        for kw in self.research_keywords:
            if kw.lower() in question_lower:
                research_score += 1
        
        has_stock_code = any(re.search(pattern, question) for pattern in self.stock_patterns)
        if has_stock_code:
            financial_score += 2
        
        has_number = bool(re.search(r'\d+', question))
        if has_number and financial_score > 0:
            financial_score += 1
        
        if "研报" in question:
            research_score += 5
        
        if "行业研报" in question or "个股研报" in question:
            research_score += 3
        
        if any(kw in question for kw in ["结合", "以及", "和"]):
            if "研报" in question:
                research_score += 2
        
        has_analysis_keyword = any(kw in question for kw in ["分析", "原因", "为什么", "解释"])
        if has_analysis_keyword:
            if "研报" in question:
                research_score += 2
            else:
                research_score += 1
        
        total_score = financial_score + research_score
        
        if total_score == 0:
            return IntentResult(
                intent=QueryIntent.UNKNOWN,
                confidence=0.5,
                reasoning="未识别到明确意图关键词，默认查询数据库",
                suggested_sources=["database"]
            )
        
        financial_ratio = financial_score / total_score if total_score > 0 else 0
        research_ratio = research_score / total_score if total_score > 0 else 0
        
        if financial_ratio > 0.65:
            intent = QueryIntent.FINANCIAL_REPORT
            confidence = financial_ratio
            reasoning = f"检测到财报相关关键词({financial_score}个)，建议查询数据库"
            suggested_sources = ["database"]
        elif research_ratio > 0.65:
            intent = QueryIntent.RESEARCH_REPORT
            confidence = research_ratio
            reasoning = f"检测到研报相关关键词({research_score}个)，建议检索研报知识库"
            suggested_sources = ["rag"]
        else:
            intent = QueryIntent.HYBRID
            confidence = max(financial_ratio, research_ratio)
            reasoning = f"检测到财报关键词({financial_score}个)和研报关键词({research_score}个)，建议综合查询"
            suggested_sources = ["database", "rag"]
        
        return IntentResult(
            intent=intent,
            confidence=confidence,
            reasoning=reasoning,
            suggested_sources=suggested_sources
        )
    
    def get_query_strategy(self, question: str) -> Dict:
        result = self.classify(question)
        
        strategy = {
            "intent": result.intent.value,
            "confidence": result.confidence,
            "reasoning": result.reasoning,
            "suggested_sources": result.suggested_sources,
            "use_database": "database" in result.suggested_sources,
            "use_rag": "rag" in result.suggested_sources,
            "priority": "database" if result.intent == QueryIntent.FINANCIAL_REPORT else "rag" if result.intent == QueryIntent.RESEARCH_REPORT else "hybrid"
        }
        
        return strategy
