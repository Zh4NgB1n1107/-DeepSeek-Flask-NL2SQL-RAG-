import os
import json
import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum

import requests
from loguru import logger

from app.services.nl2sql.intent_recognizer import IntentType


@dataclass
class LLMIntentResult:
    intent_type: IntentType
    confidence: float
    companies: List[str]
    stock_codes: List[str]
    indicators: List[str]
    time_info: Dict[str, Any]
    sort_info: Dict[str, Any]
    aggregation: Optional[str]
    comparison_type: Optional[str]
    needs_clarification: bool
    clarification_question: Optional[str] = None
    reasoning: Optional[str] = None


class LLMNL2SQLService:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY", "")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.getenv("DEEPSEEK_REASONER_MODEL", "deepseek-reasoner")
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "4096"))
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.1"))
        
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        })
    
    def understand_query(self, query: str, context: Dict = None) -> LLMIntentResult:
        system_prompt = self._get_system_prompt()
        user_prompt = self._get_user_prompt(query, context)
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        try:
            response = self._chat(messages)
            
            if response:
                return self._parse_response(query, response)
        except Exception as e:
            logger.error(f"LLM理解失败: {e}")
        
        return self._fallback_understand(query)
    
    def _chat(self, messages: List[Dict]) -> Optional[str]:
        if not self.api_key:
            logger.warning("DeepSeek API Key未配置，使用规则匹配")
            return None
        
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature
        }
        
        try:
            response = self.session.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                timeout=120
            )
            response.raise_for_status()
            
            result = response.json()
            return result.get("choices", [{}])[0].get("message", {}).get("content", "")
        except Exception as e:
            logger.error(f"LLM请求失败: {e}")
            return None
    
    def _get_system_prompt(self) -> str:
        return """你是财务数据查询专家。分析用户问题并返回JSON。

意图类型: basic_query, trend_analysis, ranking_stat, comparison, aggregation, follow_up

公司: 华润三九, 金花股份, 同仁堂, 云南白药, 片仔癀, 白云山, 东阿阿胶, 天士力, 以岭药业等

指标: 营业收入, 净利润, 利润总额, 总资产, 净资产, EPS, ROE, 毛利率, 净利率等

时间格式与报告期映射（非常重要，必须严格遵守）:
- 年报 → periods=["FY"], granularity="year"
- 半年报/中期报 → periods=["H1"], granularity="half_year"
- 一季报/第一季度 → periods=["Q1"], granularity="quarter"
- 二季报/第二季度 → periods=["Q2"], granularity="quarter"
- 三季报/第三季度 → periods=["Q3"], granularity="quarter"
- 四季报/第四季度 → periods=["Q4"], granularity="quarter"

示例解析：
- "2023年年报" → start_year=2023, end_year=2023, periods=["FY"], granularity="year"
- "2024年半年报" → start_year=2024, end_year=2024, periods=["H1"]
- "2023年一季报" → start_year=2023, end_year=2023, periods=["Q1"], granularity="quarter"
- "2022-2025年第三季度" → start_year=2022, end_year=2025, periods=["Q3"], granularity="quarter"
- "2020-2024年年报" → start_year=2020, end_year=2024, periods=["FY"], granularity="year"

重要：当用户提到"年报"、"年度报告"、"年度"时，必须设置periods为["FY"]！
重要：当用户提到"半年报"、"中期"、"中期报告"时，必须设置periods为["H1"]！

缺少公司/指标/时间时设置needs_clarification=true并提供clarification_question

返回JSON格式:
{"intent":"basic_query","confidence":0.95,"companies":["公司名"],"indicators":["指标名"],"time_info":{"start_year":2023,"end_year":2023,"periods":["FY"],"granularity":"year"},"needs_clarification":false,"reasoning":"说明"}"""
    
    def _get_user_prompt(self, query: str, context: Dict = None) -> str:
        context_str = ""
        if context:
            context_str = f"\n【上下文信息】\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        
        return f"""请分析以下财务查询问题，提取关键信息：

【用户问题】
{query}
{context_str}

请输出JSON格式的分析结果。"""
    
    def _parse_response(self, query: str, response: str) -> LLMIntentResult:
        try:
            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            
            if json_start == -1:
                return self._fallback_understand(query)
            
            json_str = response[json_start:json_end]
            data = json.loads(json_str)
            
            intent_str = data.get("intent", "unknown")
            intent_map = {
                "basic_query": IntentType.BASIC_QUERY,
                "trend_analysis": IntentType.TREND_ANALYSIS,
                "ranking_stat": IntentType.RANKING_STAT,
                "comparison": IntentType.COMPARISON,
                "aggregation": IntentType.AGGREGATION,
                "follow_up": IntentType.FOLLOW_UP,
                "unknown": IntentType.UNKNOWN,
                "财务指标查询": IntentType.BASIC_QUERY,
                "基础查询": IntentType.BASIC_QUERY,
                "查询": IntentType.BASIC_QUERY
            }
            intent_type = intent_map.get(intent_str, IntentType.BASIC_QUERY)
            
            needs_clarification = data.get("needs_clarification", False)
            clarification_question = data.get("clarification_question")
            time_info = data.get("time_info", {})
            companies = data.get("companies", [])
            indicators = data.get("indicators", [])
            reasoning = data.get("reasoning", "")
            
            research_keywords = [
                "研报", "医保目录", "新增", "政策", "产品有哪些", "哪些产品",
                "行业", "市场", "评级", "推荐", "管线"
            ]
            is_research_style = any(keyword in query for keyword in research_keywords)

            if not needs_clarification and not is_research_style:
                if not time_info or (not time_info.get("start_year") and not time_info.get("end_year") and not time_info.get("periods")):
                    needs_clarification = True
                    clarification_question = "请问您想查询哪个年份或报告期的数据？例如：2023年年报、2024年三季报等。"
                    logger.info(f"自动检测到缺少时间信息，设置needs_clarification=True")
            
            if not needs_clarification and not companies and not is_research_style:
                needs_clarification = True
                clarification_question = "请问您想查询哪家公司的数据？"
                logger.info(f"自动检测到缺少公司信息，设置needs_clarification=True")
            
            if not needs_clarification and not indicators and not is_research_style:
                needs_clarification = True
                clarification_question = "请问您想查询哪个财务指标？例如：营业收入、净利润、ROE等。"
                logger.info(f"自动检测到缺少指标信息，设置needs_clarification=True")
            
            return LLMIntentResult(
                intent_type=intent_type,
                confidence=data.get("confidence", 0.8),
                companies=companies,
                stock_codes=data.get("stock_codes", []),
                indicators=indicators,
                time_info=time_info,
                sort_info=data.get("sort_info", {}),
                aggregation=data.get("aggregation"),
                comparison_type=data.get("comparison_type"),
                needs_clarification=needs_clarification,
                clarification_question=clarification_question,
                reasoning=reasoning
            )
        except Exception as e:
            logger.error(f"解析LLM响应失败: {e}")
            return self._fallback_understand(query)
    
    def _fallback_understand(self, query: str) -> LLMIntentResult:
        intent_type = IntentType.BASIC_QUERY
        confidence = 0.5
        
        query_lower = query.lower()
        
        if any(kw in query_lower for kw in ["趋势", "变化", "增长", "历年", "历史"]):
            intent_type = IntentType.TREND_ANALYSIS
        elif any(kw in query_lower for kw in ["排名", "前", "top", "最大", "最高"]):
            intent_type = IntentType.RANKING_STAT
        elif any(kw in query_lower for kw in ["对比", "比较", "相比"]):
            intent_type = IntentType.COMPARISON
        elif any(kw in query_lower for kw in ["总计", "合计", "平均", "汇总"]):
            intent_type = IntentType.AGGREGATION
        
        companies = self._extract_companies(query)
        stock_codes = self._extract_stock_codes(query)
        indicators = self._extract_indicators(query)
        
        return LLMIntentResult(
            intent_type=intent_type,
            confidence=confidence,
            companies=companies,
            stock_codes=stock_codes,
            indicators=indicators,
            time_info={},
            sort_info={},
            aggregation=None,
            comparison_type=None,
            needs_clarification=False
        )
    
    def _extract_companies(self, query: str) -> List[str]:
        # 完整的66家中药上市公司列表
        known_companies = [
            "华润三九", "金花股份", "同仁堂", "云南白药", "片仔癀",
            "白云山", "桂林三金", "千金药业", "香雪制药", "羚锐制药",
            "太龙药业", "中恒集团", "太极集团", "沃华医药", "维康药业",
            "恩威医药", "盘龙药业", "葵花药业", "贵州百灵", "通化金马",
            "九芝堂", "津药达仁堂", "东阿阿胶", "广誉远", "天士力",
            "以岭药业", "康美药业", "康恩贝", "江中药业", "健民集团",
            "马应龙", "寿仙谷", "新天药业", "汉森制药", "紫鑫药业",
            "佐力药业", "方盛制药", "奇正藏药", "达仁堂", "康芝药业",
            "陇神戎发", "振东制药", "亚宝药业", "精华制药", "步长制药",
            "济川药业", "红日药业", "昆药集团", "信邦制药", "吉林敖东",
            "华神科技", "龙津药业", "特一药业", "众生药业", "嘉应制药",
            "大理药业", "启迪药业", "康缘药业", "仁和药业", "华润双鹤",
            "国药股份", "上海医药", "华东医药", "复星医药", "恒瑞医药",
            "科伦药业"
        ]

        companies = []
        for company in known_companies:
            if company in query:
                companies.append(company)

        # 扩展的别名映射
        aliases = {
            # 简称
            "三九": "华润三九", "999": "华润三九", "华润": "华润三九",
            "白药": "云南白药", "东阿": "东阿阿胶", "广誉": "广誉远",
            "天士": "天士力", "以岭": "以岭药业", "金花": "金花股份",
            "三金": "桂林三金", "千金": "千金药业", "香雪": "香雪制药",
            "羚锐": "羚锐制药", "太龙": "太龙药业", "太极": "太极集团",
            "沃华": "沃华医药", "维康": "维康药业", "恩威": "恩威医药",
            "盘龙": "盘龙药业", "葵花": "葵花药业", "百灵": "贵州百灵",
            "金马": "通化金马", "九芝": "九芝堂", "康美": "康美药业",
            "康恩": "康恩贝", "江中": "江中药业", "健民": "健民集团",
            "寿仙": "寿仙谷", "新天": "新天药业", "汉森": "汉森制药",
            "紫鑫": "紫鑫药业", "佐力": "佐力药业", "方盛": "方盛制药",
            "奇正": "奇正藏药", "康芝": "康芝药业", "陇神": "陇神戎发",
            "振东": "振东制药", "亚宝": "亚宝药业", "精华": "精华制药",
            "步长": "步长制药", "济川": "济川药业", "红日": "红日药业",
            "昆药": "昆药集团", "信邦": "信邦制药", "敖东": "吉林敖东",
            "华神": "华神科技", "龙津": "龙津药业", "特一": "特一药业",
            "众生": "众生药业", "嘉应": "嘉应制药", "大理": "大理药业",
            "启迪": "启迪药业", "康缘": "康缘药业", "仁和": "仁和药业",
            # 股票代码
            "600332": "白云山", "000538": "云南白药", "600436": "片仔癀",
            "000423": "东阿阿胶", "600085": "同仁堂", "000999": "华润三九",
            "600080": "金花股份", "002737": "葵花药业", "002603": "以岭药业",
        }

        for alias, full_name in aliases.items():
            if alias in query and full_name not in companies:
                companies.append(full_name)

        return companies
    
    def _extract_stock_codes(self, query: str) -> List[str]:
        code_pattern = r"\b(\d{6})\b"
        return re.findall(code_pattern, query)
    
    def _extract_indicators(self, query: str) -> List[str]:
        # 完整的指标关键词映射
        indicator_keywords = {
            "营业收入": ["营业收入", "营收", "收入", "主营收入", "营业总收入"],
            "净利润": ["净利润", "净利"],
            "利润总额": ["利润总额", "利润"],
            "扣非净利润": ["扣非净利润", "扣非", "扣除非经常性"],
            "总资产": ["总资产", "资产总计", "资产总额"],
            "净资产": ["净资产", "所有者权益", "股东权益"],
            "每股收益": ["每股收益", "EPS", "每股盈利"],
            "净资产收益率": ["净资产收益率", "ROE", "收益率"],
            "毛利率": ["毛利率", "销售毛利率"],
            "净利率": ["净利率", "销售净利率"],
            "经营现金流": ["经营现金流", "经营性现金流量净额", "经营活动现金流"],
            "投资现金流": ["投资现金流", "投资性现金流量净额", "投资活动现金流"],
            "筹资现金流": ["筹资现金流", "筹资性现金流量净额", "融资活动现金流"],
            "资产负债率": ["资产负债率", "负债率"],
            "销售费用": ["销售费用"],
            "管理费用": ["管理费用"],
            "研发费用": ["研发费用", "研发投入"],
            "财务费用": ["财务费用"],
            "营业成本": ["营业成本", "成本"],
            "存货": ["存货", "库存"],
            "应收账款": ["应收账款", "应收"],
            "货币资金": ["货币资金", "现金"],
            "流动资产": ["流动资产"],
            "流动负债": ["流动负债"],
            "短期借款": ["短期借款"],
            "未分配利润": ["未分配利润"],
            "存货周转率": ["存货周转率", "存货周转"],
            "流动比率": ["流动比率"],
            "销售费用率": ["销售费用率", "销售费用占比"],
            "研发费用占比": ["研发费用占比", "研发占比", "研发投入占比"],
        }

        indicators = []
        for indicator, keywords in indicator_keywords.items():
            for kw in keywords:
                if kw in query:
                    if indicator not in indicators:
                        indicators.append(indicator)
                    break

        return indicators
