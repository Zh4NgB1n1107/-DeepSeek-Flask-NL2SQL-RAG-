import re
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum

from loguru import logger


class TimeGranularity(Enum):
    YEAR = "year"
    QUARTER = "quarter"
    HALF_YEAR = "half_year"
    MONTH = "month"


@dataclass
class TimeRange:
    start_year: Optional[int] = None
    end_year: Optional[int] = None
    start_period: Optional[str] = None
    end_period: Optional[str] = None
    granularity: TimeGranularity = TimeGranularity.YEAR
    periods: List[str] = field(default_factory=list)


@dataclass
class SlotResult:
    companies: List[str]
    stock_codes: List[str]
    indicators: List[str]
    indicator_fields: List[str]
    time_range: Optional[TimeRange]
    sort_by: Optional[str]
    sort_order: Optional[str]
    top_n: Optional[int]
    aggregation: Optional[str]
    comparison_type: Optional[str]
    raw_slots: Dict[str, Any]
    missing_slots: List[str]


class SlotExtractor:
    def __init__(self):
        self.indicator_mapping = {
            "营业收入": "total_operating_revenue",
            "营业总收入": "total_operating_revenue",
            "营收": "total_operating_revenue",
            "收入": "total_operating_revenue",
            "主营业务收入": "total_operating_revenue",
            "净利润": "net_profit_10k_yuan",
            "归母净利润": "net_profit_10k_yuan",
            "利润": "net_profit_10k_yuan",
            "利润总额": "total_profit",
            "净利": "net_profit_10k_yuan",
            "营业利润": "net_profit_10k_yuan",
            "总资产": "asset_total_assets",
            "资产总计": "asset_total_assets",
            "资产": "asset_total_assets",
            "负债合计": "liability_total_liabilities",
            "总负债": "liability_total_liabilities",
            "负债": "liability_total_liabilities",
            "所有者权益": "equity_total_owners_equity",
            "净资产": "equity_total_owners_equity",
            "权益": "equity_total_owners_equity",
            "股东权益": "equity_total_owners_equity",
            "每股收益": "eps",
            "EPS": "eps",
            "净资产收益率": "roe",
            "ROE": "roe",
            "收益率": "roe",
            "毛利率": "gross_profit_margin",
            "销售毛利率": "gross_profit_margin",
            "净利率": "net_profit_margin",
            "销售净利率": "net_profit_margin",
            "货币资金": "asset_cash_and_cash_equivalents",
            "现金": "asset_cash_and_cash_equivalents",
            "应收账款": "asset_accounts_receivable",
            "应收": "asset_accounts_receivable",
            "存货": "asset_inventory",
            "固定资产": "asset_fixed_assets",
            "营业成本": "operating_expense_cost_of_sales",
            "成本": "operating_expense_cost_of_sales",
            "营业总成本": "total_operating_expenses",
            "销售费用": "operating_expense_selling_expenses",
            "管理费用": "operating_expense_administrative_expenses",
            "财务费用": "operating_expense_financial_expenses",
            "研发费用": "operating_expense_rnd_expenses",
            "经营现金流": "operating_cf_net_amount",
            "经营活动现金流": "operating_cf_net_amount",
            "经营性现金流": "operating_cf_net_amount",
            "现金流": "operating_cf_net_amount",
            "投资活动现金流": "investing_cf_net_amount",
            "筹资活动现金流": "financing_cf_net_amount",
            "财务数据": "total_operating_revenue",
            "财报": "total_operating_revenue",
            "业绩": "total_operating_revenue",
            "经营情况": "total_operating_revenue",
            "扣非净利润": "net_profit_excl_non_recurring",
            "扣除非经常性损益后的净利润": "net_profit_excl_non_recurring",
            "资产负债率": "asset_liability_ratio",
            "每股净资产": "net_asset_per_share",
            "每股经营现金流": "operating_cf_per_share",
            "营业收入同比增长率": "operating_revenue_yoy_growth",
            "营业总收入同比增长率": "operating_revenue_yoy_growth",
            "营业收入同比增长": "operating_revenue_yoy_growth",
            "营业总收入同比增长": "operating_revenue_yoy_growth",
            "营收同比增长率": "operating_revenue_yoy_growth",
            "营收同比增长": "operating_revenue_yoy_growth",
            "营业收入环比增长率": "operating_revenue_qoq_growth",
            "净利润同比增长率": "net_profit_yoy_growth",
            "净利润环比增长率": "net_profit_qoq_growth",
            "短期借款": "liability_short_term_borrowing",
            "长期借款": "liability_long_term_borrowing",
            "未分配利润": "equity_undistributed_profit",
        }
        
        self.company_aliases = {
            "999": "华润三九",
            "三九": "华润三九",
            "华润": "华润三九",
            "三金": "桂林三金",
            "桂林三金": "桂林三金",
            "千金": "千金药业",
            "香雪": "香雪制药",
            "白药": "云南白药",
            "片仔癀": "片仔癀",
            "同仁堂": "同仁堂",
            "达仁堂": "津药达仁堂",
            "津药达仁堂": "津药达仁堂",
            "羚锐": "羚锐制药",
            "太龙": "太龙药业",
            "中恒": "中恒集团",
            "太极": "太极集团",
            "白云山": "白云山",
            "广药": "白云山",
            "金花": "金花股份",
            "沃华": "沃华医药",
            "维康": "维康药业",
            "恩威": "恩威医药",
            "盘龙": "盘龙药业",
            "葵花": "葵花药业",
            "百灵": "贵州百灵",
            "通化金马": "通化金马",
            "九芝堂": "九芝堂",
            "健民": "健民集团",
            "康芝": "康芝药业",
            "康美": "康美药业",
            "新天": "新天药业",
            "广誉远": "广誉远",
        }
        
        self.table_mapping = {
            "营业收入": "income_sheet",
            "营业总收入": "income_sheet",
            "净利润": "income_sheet",
            "利润总额": "income_sheet",
            "营业利润": "income_sheet",
            "营业成本": "income_sheet",
            "营业总成本": "income_sheet",
            "销售费用": "income_sheet",
            "管理费用": "income_sheet",
            "财务费用": "income_sheet",
            "研发费用": "income_sheet",
            "总资产": "balance_sheet",
            "负债": "balance_sheet",
            "所有者权益": "balance_sheet",
            "货币资金": "balance_sheet",
            "应收账款": "balance_sheet",
            "存货": "balance_sheet",
            "固定资产": "balance_sheet",
            "短期借款": "balance_sheet",
            "长期借款": "balance_sheet",
            "未分配利润": "balance_sheet",
            "每股收益": "core_performance_indicators_sheet",
            "净资产收益率": "core_performance_indicators_sheet",
            "毛利率": "core_performance_indicators_sheet",
            "净利率": "core_performance_indicators_sheet",
            "ROE": "core_performance_indicators_sheet",
            "EPS": "core_performance_indicators_sheet",
            "现金流": "cash_flow_sheet",
            "经营现金流": "cash_flow_sheet",
            "投资现金流": "cash_flow_sheet",
            "筹资现金流": "cash_flow_sheet",
            "营业收入同比增长率": "core_performance_indicators_sheet",
            "营业总收入同比增长率": "core_performance_indicators_sheet",
            "营业收入同比增长": "core_performance_indicators_sheet",
            "营业总收入同比增长": "core_performance_indicators_sheet",
            "营收同比增长率": "core_performance_indicators_sheet",
            "营收同比增长": "core_performance_indicators_sheet",
            "净利润同比增长率": "core_performance_indicators_sheet",
            "净利润环比增长率": "core_performance_indicators_sheet",
        }
        
        self.aggregation_keywords = {
            "总计": "SUM",
            "合计": "SUM",
            "平均": "AVG",
            "均值": "AVG",
            "最大值": "MAX",
            "最高": "MAX",
            "最小值": "MIN",
            "最低": "MIN",
            "计数": "COUNT",
            "数量": "COUNT",
            "有多少": "COUNT",
            "几家": "COUNT",
        }
        
        self.sort_keywords = {
            "升序": "ASC",
            "从小到大": "ASC",
            "降序": "DESC",
            "从大到小": "DESC",
            "从高到低": "DESC",
            "从低到高": "ASC",
        }
        self.chinese_number_map = {
            "一": 1,
            "二": 2,
            "三": 3,
            "四": 4,
            "五": 5,
            "六": 6,
            "七": 7,
            "八": 8,
            "九": 9,
            "十": 10,
            "两": 2,
        }
    
    def extract(self, query: str, context: Dict = None) -> SlotResult:
        companies = self._extract_companies(query)
        stock_codes = self._extract_stock_codes(query)
        indicators = self._extract_indicators(query)
        
        if not indicators:
            indicators = ["营业收入"]
            logger.info(f"未识别到财务指标，使用默认指标: {indicators}")
        
        indicator_fields = [self.indicator_mapping.get(ind, ind) for ind in indicators]
        time_range = self._extract_time_range(query)
        sort_by, sort_order = self._extract_sort_info(query)
        top_n = self._extract_top_n(query)
        aggregation = self._extract_aggregation(query)
        comparison_type = self._extract_comparison_type(query)
        value_filter = self._extract_value_filter(query)
        source_table = self._extract_source_table(query)
        source_tables = self._extract_source_tables(query)
        
        raw_slots = {
            "question": query,
            "companies": companies,
            "stock_codes": stock_codes,
            "indicators": indicators,
            "time_range": time_range,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "top_n": top_n,
            "aggregation": aggregation,
            "value_filter": value_filter,
            "source_table": source_table,
            "source_tables": source_tables,
        }
        
        missing_slots = self._identify_missing_slots(
            companies, stock_codes, indicators, time_range, query
        )
        
        return SlotResult(
            companies=companies,
            stock_codes=stock_codes,
            indicators=indicators,
            indicator_fields=indicator_fields,
            time_range=time_range,
            sort_by=sort_by,
            sort_order=sort_order,
            top_n=top_n,
            aggregation=aggregation,
            comparison_type=comparison_type,
            raw_slots=raw_slots,
            missing_slots=missing_slots
        )
    
    def _extract_companies(self, query: str) -> List[str]:
        companies = []
        
        for alias, full_name in self.company_aliases.items():
            if alias in query:
                companies.append(full_name)
        
        known_companies = [
            "华润三九", "金花股份", "同仁堂", "云南白药", "片仔癀",
            "贵州茅台", "五粮液", "招商银行", "中国平安", "工商银行",
            "建设银行", "农业银行", "中国银行", "交通银行", "浦发银行",
            "民生银行", "兴业银行", "光大银行", "中信银行", "华夏银行",
            "比亚迪", "宁德时代", "隆基绿能", "通威股份", "阳光电源",
            "恒瑞医药", "药明康德", "迈瑞医疗", "爱尔眼科", "长春高新",
            "白云山", "桂林三金", "千金药业", "香雪制药", "羚锐制药",
            "太龙药业", "中恒集团", "太极集团", "沃华医药", "维康药业",
            "恩威医药", "盘龙药业", "葵花药业", "贵州百灵", "通化金马",
            "九芝堂", "津药达仁堂", "健民集团", "康芝药业", "康美药业",
            "新天药业", "广誉远",
        ]
        
        for company in known_companies:
            if company in query and company not in companies:
                companies.append(company)
        
        if not companies:
            company_patterns = [
                r"([\u4e00-\u9fa5]{2,4})股份",
                r"([\u4e00-\u9fa5]{2,4})集团",
                r"([\u4e00-\u9fa5]{2,4})药业",
                r"([\u4e00-\u9fa5]{2,4})制药",
            ]
            
            for pattern in company_patterns:
                matches = re.findall(pattern, query)
                for match in matches:
                    normalized = self._normalize_company_candidate(match)
                    if len(normalized) >= 2 and normalized not in ["股份", "集团", "公司", "药业", "制药"]:
                        companies.append(normalized)
        
        return list(set(companies))

    def _normalize_company_candidate(self, candidate: str) -> str:
        candidate = re.sub(r'^(?:\d{4}年)?(?:第?[一二三四]季度|[一二三四]季度|前三季度|前二季度|前一季度)', '', candidate)
        return candidate.strip("：:，,（）() ")
    
    def _extract_stock_codes(self, query: str) -> List[str]:
        stock_codes = []

        for match in re.finditer(r'(?<!\d)(\d{6})(?!\d)', query):
            code = match.group(1)
            start, end = match.span(1)
            left_context = query[max(0, start - 3):start]
            right_context = query[end:end + 4]

            # 金额/阈值常出现“100000万元”“即100000万元”等，不应识别为股票代码
            if any(token in left_context for token in ["超过", "低于", "大于", "小于", "即"]):
                continue
            if any(token in right_context for token in ["万元", "亿元", "万", "亿", "%"]):
                continue
            stock_codes.append(code)

        return list(set(stock_codes))
    
    def _extract_indicators(self, query: str) -> List[str]:
        # 先处理增长率类长短词冲突，避免被“营业总收入/营业收入”提前吞掉
        growth_aliases = [
            "营业总收入同比增长率",
            "营业收入同比增长率",
            "营业总收入同比增长",
            "营业收入同比增长",
            "营收同比增长率",
            "营收同比增长",
            "净利润同比增长率",
            "净利润同比增长",
            "营业总收入环比增长率",
            "营业收入环比增长率",
            "营业总收入环比增长",
            "营业收入环比增长",
            "净利润环比增长率",
            "净利润环比增长",
        ]
        for alias in growth_aliases:
            if alias in query:
                return [alias]

        matched = []
        for indicator in self.indicator_mapping.keys():
            if indicator in query:
                matched.append(indicator)

        matched = sorted(set(matched), key=len, reverse=True)
        indicators = []
        for indicator in matched:
            if any(indicator in existing for existing in indicators):
                continue
            indicators.append(indicator)

        return indicators
    
    def _extract_time_range(self, query: str) -> Optional[TimeRange]:
        time_range = TimeRange()
        current_year = datetime.now().year
        query_for_year = re.sub(r'(?<!\d)\d{6}(?!\d)', ' ', query)

        relative_year_patterns = [
            (r'去年', current_year - 1),
            (r'今年', current_year),
            (r'前年', current_year - 2),
        ]
        for pattern, year in relative_year_patterns:
            if re.search(pattern, query):
                time_range.start_year = year
                time_range.end_year = year
                break

        near_year_match = re.search(r'近\s*(\d+|[一二三四五六七八九十两])\s*年', query)
        if near_year_match:
            span_text = near_year_match.group(1)
            span = int(span_text) if span_text.isdigit() else self.chinese_number_map.get(span_text, 3)
            time_range.start_year = current_year - span
            time_range.end_year = current_year - 1
            time_range.granularity = TimeGranularity.YEAR
            return time_range

        if re.search(r'近几年', query):
            time_range.start_year = current_year - 5
            time_range.end_year = current_year - 1
            time_range.granularity = TimeGranularity.YEAR
            return time_range

        range_match = re.search(r'(\d{4})\s*年?\s*[-至到]\s*(\d{4})\s*年?', query_for_year)
        if not range_match:
            range_match = re.search(r'(\d{4})\s*年\s*至\s*(\d{4})\s*年?', query_for_year)
        if range_match:
            time_range.start_year = int(range_match.group(1))
            time_range.end_year = int(range_match.group(2))

        year_pattern = r"(\d{4})\s*年"
        years = re.findall(year_pattern, query_for_year)
        
        if years and not (time_range.start_year and time_range.end_year):
            years = [int(y) for y in years]
            time_range.start_year = min(years)
            time_range.end_year = max(years)
        
        quarter_patterns = [
            (r"(\d{4})\s*年?\s*前\s*三季度", "Q3"),
            (r"(\d{4})\s*年?\s*前三季度", "Q3"),
            (r"(\d{4})\s*年?\s*第?\s*一?\s*季", "Q1"),
            (r"(\d{4})\s*年?\s*第?\s*二?\s*季", "Q2"),
            (r"(\d{4})\s*年?\s*第?\s*三?\s*季", "Q3"),
            (r"(\d{4})\s*年?\s*第?\s*四?\s*季", "Q4"),
            (r"(\d{4})\s*Q1", "Q1"),
            (r"(\d{4})\s*Q2", "Q2"),
            (r"(\d{4})\s*Q3", "Q3"),
            (r"(\d{4})\s*Q4", "Q4"),
            (r"(\d{4})\s*半年报", "H1"),
            (r"(\d{4})\s*年报", "FY"),
        ]
        period_only_patterns = [
            (r"前\s*三季度", "Q3"),
            (r"第?\s*三?\s*季度", "Q3"),
            (r"三季报", "Q3"),
            (r"第?\s*二?\s*季度", "Q2"),
            (r"半年报|上半年|中报|中期", "H1"),
            (r"第?\s*一?\s*季度", "Q1"),
            (r"一季报", "Q1"),
            (r"第?\s*四?\s*季度", "Q4"),
            (r"四季报", "Q4"),
            (r"年报|全年", "FY"),
        ]
        
        periods = []
        has_year_range_connector = bool(re.search(r'\d{4}\s*年?\s*[至到-]\s*\d{4}\s*年?', query_for_year))
        for pattern, period in quarter_patterns:
            if re.search(pattern, query):
                years_in_match = re.findall(r"(\d{4})", query_for_year)
                if (
                    has_year_range_connector
                    and time_range.start_year
                    and time_range.end_year
                    and time_range.start_year <= time_range.end_year
                ):
                    for year in range(time_range.start_year, time_range.end_year + 1):
                        periods.append(f"{year}{period}")
                elif years_in_match:
                    for year in years_in_match:
                        periods.append(f"{year}{period}")
                elif time_range.start_year and time_range.end_year and time_range.start_year <= time_range.end_year:
                    for year in range(time_range.start_year, time_range.end_year + 1):
                        periods.append(f"{year}{period}")

        if not periods:
            for pattern, period in period_only_patterns:
                if re.search(pattern, query):
                    if time_range.start_year and time_range.end_year and time_range.start_year <= time_range.end_year:
                        for year in range(time_range.start_year, time_range.end_year + 1):
                            periods.append(f"{year}{period}")
                    else:
                        periods.append(period)
                    break

        if periods:
            time_range.periods = list(dict.fromkeys(periods))
            time_range.granularity = TimeGranularity.QUARTER
        
        if "历年" in query or "历史" in query:
            time_range.granularity = TimeGranularity.YEAR
        
        if time_range.start_year or time_range.periods:
            return time_range
        
        return None
    
    def _extract_sort_info(self, query: str) -> tuple:
        sort_by = None
        sort_order = None
        
        for keyword, order in self.sort_keywords.items():
            if keyword in query:
                sort_order = order
                break
        
        for indicator in self.indicator_mapping.keys():
            if indicator in query:
                sort_by = self.indicator_mapping[indicator]
                break
        
        if "排名" in query or re.search(r'前\s*\d+', query, re.IGNORECASE):
            if not sort_order:
                sort_order = "DESC"
        
        return sort_by, sort_order
    
    def _extract_top_n(self, query: str) -> Optional[int]:
        top_n_patterns = [
            r"前\s*(\d+)",
            r"top\s*(\d+)",
            r"前(\d+)名",
            r"前(\d+)个",
        ]
        
        for pattern in top_n_patterns:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                return int(match.group(1))
        
        return None
    
    def _extract_aggregation(self, query: str) -> Optional[str]:
        for keyword, agg in self.aggregation_keywords.items():
            if keyword in query:
                return agg
        return None
    
    def _extract_comparison_type(self, query: str) -> Optional[str]:
        if "同比" in query:
            return "yoy"
        if "环比" in query:
            return "qoq"
        if "对比" in query or "比较" in query:
            return "comparison"
        return None

    def _extract_value_filter(self, query: str) -> Optional[Dict[str, Any]]:
        patterns = [
            (r'(超过|高于|大于|多于)\s*(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿元|亿|万元|万|元)?', 'gt'),
            (r'(不少于|不低于|至少)\s*(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿元|亿|万元|万|元)?', 'gte'),
            (r'(低于|少于|小于)\s*(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿元|亿|万元|万|元)?', 'lt'),
            (r'(不超过|不高于|至多)\s*(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿元|亿|万元|万|元)?', 'lte'),
        ]

        for pattern, op in patterns:
            match = re.search(pattern, query)
            if not match:
                continue

            value = float(match.group(2))
            unit = match.group(3) or "万元"
            return {
                "op": op,
                "value": self._normalize_amount_to_10k_yuan(value, unit),
                "raw_value": value,
                "raw_unit": unit,
            }

        return None

    def _normalize_amount_to_10k_yuan(self, value: float, unit: str) -> float:
        unit = unit.strip()
        multipliers = {
            "元": 1 / 10000,
            "万": 1,
            "万元": 1,
            "亿": 10000,
            "亿元": 10000,
            "十亿": 100000,
            "百亿": 1000000,
            "千亿": 10000000,
            "万亿": 100000000,
        }
        return value * multipliers.get(unit, 1)

    def _extract_source_table(self, query: str) -> Optional[str]:
        tables = self._extract_source_tables(query)
        return tables[0] if tables else None

    def _extract_source_tables(self, query: str) -> List[str]:
        source_table_keywords = {
            "资产负债表": "balance_sheet",
            "利润表": "income_sheet",
            "核心业绩指标表": "core_performance_indicators_sheet",
            "现金流量表": "cash_flow_sheet",
        }
        tables = []
        for keyword, table_name in source_table_keywords.items():
            if keyword in query:
                tables.append(table_name)
        return tables
    
    def _identify_missing_slots(
        self, 
        companies: List[str], 
        stock_codes: List[str], 
        indicators: List[str], 
        time_range: Optional[TimeRange],
        query: str
    ) -> List[str]:
        missing = []
        
        if not companies and not stock_codes:
            if "所有" not in query and "全部" not in query and "排名" not in query:
                missing.append("公司/股票代码")
        
        if "趋势" in query or "变化" in query or "历年" in query:
            if not time_range or not time_range.start_year:
                pass
        
        return missing
    
    def get_table_for_indicator(self, indicator: str) -> str:
        for key, table in self.table_mapping.items():
            if key in indicator:
                return table
        return "core_performance_indicators_sheet"
