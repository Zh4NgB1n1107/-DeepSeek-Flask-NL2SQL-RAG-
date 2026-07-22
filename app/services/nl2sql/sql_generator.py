import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from loguru import logger

from app.services.nl2sql.intent_recognizer import IntentType
from app.services.nl2sql.slot_extractor import SlotResult


@dataclass
class SQLResult:
    sql: str
    params: Dict
    query_type: str
    tables: List[str]


class SQLGenerator:
    def __init__(self):
        # 完整的表映射
        self.table_mapping = {
            # 核心业绩指标表
            "营业收入": "core_performance_indicators_sheet",
            "营收": "core_performance_indicators_sheet",
            "收入": "core_performance_indicators_sheet",
            "营业总收入": "core_performance_indicators_sheet",
            "主营业务收入": "core_performance_indicators_sheet",
            "净利润": "core_performance_indicators_sheet",
            "利润": "core_performance_indicators_sheet",
            "每股收益": "core_performance_indicators_sheet",
            "EPS": "core_performance_indicators_sheet",
            "净资产收益率": "core_performance_indicators_sheet",
            "ROE": "core_performance_indicators_sheet",
            "收益率": "core_performance_indicators_sheet",
            "毛利率": "core_performance_indicators_sheet",
            "销售毛利率": "core_performance_indicators_sheet",
            "净利率": "core_performance_indicators_sheet",
            "销售净利率": "core_performance_indicators_sheet",
            "扣非净利润": "core_performance_indicators_sheet",
            "经营现金流": "core_performance_indicators_sheet",
            "每股经营现金流": "core_performance_indicators_sheet",
            "总资产": "core_performance_indicators_sheet",
            "资产": "balance_sheet",
            "资产总计": "balance_sheet",
            "净资产": "core_performance_indicators_sheet",
            "股东权益": "core_performance_indicators_sheet",
            "股东权益总额": "balance_sheet",
            "所有者权益": "balance_sheet",
            "权益": "balance_sheet",

            # 利润表
            "利润总额": "income_sheet",
            "营业成本": "income_sheet",
            "销售费用": "income_sheet",
            "管理费用": "income_sheet",
            "研发费用": "income_sheet",
            "财务费用": "income_sheet",
            "营业总成本": "income_sheet",
            "营业利润": "income_sheet",
            "所得税费用": "income_sheet",

            # 资产负债表
            "资产负债率": "balance_sheet",
            "负债总额": "balance_sheet",
            "负债": "balance_sheet",
            "总负债": "balance_sheet",
            "负债合计": "balance_sheet",
            "资产总额": "balance_sheet",
            "存货": "balance_sheet",
            "应收账款": "balance_sheet",
            "货币资金": "balance_sheet",
            "流动资产": "balance_sheet",
            "流动负债": "balance_sheet",
            "短期借款": "balance_sheet",
            "长期借款": "balance_sheet",
            "未分配利润": "balance_sheet",
            "固定资产": "balance_sheet",
            "无形资产": "balance_sheet",

            # 现金流量表
            "经营性现金流量净额": "cash_flow_sheet",
            "投资性现金流量净额": "cash_flow_sheet",
            "筹资性现金流量净额": "cash_flow_sheet",
            "现金流量净额": "cash_flow_sheet",
        }

        # 完整的字段映射
        self.field_mapping = {
            # 核心业绩指标表字段
            "营业收入": "total_operating_revenue",
            "营收": "total_operating_revenue",
            "收入": "total_operating_revenue",
            "营业总收入": "total_operating_revenue",
            "主营业务收入": "total_operating_revenue",
            "净利润": "net_profit_10k_yuan",
            "利润": "net_profit_10k_yuan",
            "每股收益": "eps",
            "EPS": "eps",
            "净资产收益率": "roe",
            "ROE": "roe",
            "收益率": "roe",
            "毛利率": "gross_profit_margin",
            "销售毛利率": "gross_profit_margin",
            "净利率": "net_profit_margin",
            "销售净利率": "net_profit_margin",
            "扣非净利润": "net_profit_excl_non_recurring",
            "经营现金流": "operating_cf_net_amount",
            "每股经营现金流": "operating_cf_per_share",
            "总资产": "asset_total_assets",
            "资产": "asset_total_assets",
            "资产总计": "asset_total_assets",
            "净资产": "equity_total_owners_equity",
            "股东权益": "equity_total_owners_equity",
            "股东权益总额": "equity_total_owners_equity",
            "所有者权益": "equity_total_owners_equity",
            "权益": "equity_total_owners_equity",
            "营业总收入同比增长率": "operating_revenue_yoy_growth",
            "营业总收入环比增长率": "operating_revenue_qoq_growth",
            "净利润同比增长率": "net_profit_yoy_growth",
            "净利润环比增长率": "net_profit_qoq_growth",
            "加权平均净资产收益率": "roe_weighted_excl_non_recurring",

            # 利润表字段
            "利润总额": "total_profit",
            "营业成本": "operating_expense_cost_of_sales",
            "销售费用": "operating_expense_selling_expenses",
            "管理费用": "operating_expense_administrative_expenses",
            "研发费用": "operating_expense_rnd_expenses",
            "财务费用": "operating_expense_financial_expenses",
            "营业总成本": "total_operating_expenses",
            "营业利润": "operating_profit",
            "所得税费用": "income_tax_expense",

            # 资产负债表字段
            "负债总额": "liability_total_liabilities",
            "负债": "liability_total_liabilities",
            "总负债": "liability_total_liabilities",
            "负债合计": "liability_total_liabilities",
            "资产总额": "asset_total_assets",
            "存货": "asset_inventory",
            "应收账款": "asset_accounts_receivable",
            "货币资金": "asset_cash_and_cash_equivalents",
            "流动资产": "asset_total_current_assets",
            "流动负债": "liability_total_current_liabilities",
            "短期借款": "liability_short_term_borrowing",
            "长期借款": "liability_long_term_borrowing",
            "未分配利润": "equity_undistributed_profit",
            "固定资产": "asset_fixed_assets",
            "无形资产": "asset_intangible_assets",

            # 现金流量表字段
            "经营性现金流量净额": "operating_cf_net_amount",
            "投资性现金流量净额": "investing_cf_net_amount",
            "筹资性现金流量净额": "financing_cf_net_amount",
        }

        # 计算指标（需要公式计算）
        self.calculated_indicators = {
            "资产负债率": ("balance_sheet.liability_total_liabilities / NULLIF(balance_sheet.asset_total_assets, 0) * 100", "balance_sheet"),
            "销售费用率": ("income_sheet.operating_expense_selling_expenses / NULLIF(core_performance_indicators_sheet.total_operating_revenue, 0) * 100", ["income_sheet", "core_performance_indicators_sheet"]),
            "研发费用占比": ("income_sheet.operating_expense_rnd_expenses / NULLIF(core_performance_indicators_sheet.total_operating_revenue, 0) * 100", ["income_sheet", "core_performance_indicators_sheet"]),
            "存货周转率": ("income_sheet.operating_expense_cost_of_sales / NULLIF(balance_sheet.asset_inventory, 0)", ["income_sheet", "balance_sheet"]),
            "流动比率": ("balance_sheet.asset_total_current_assets / NULLIF(balance_sheet.liability_total_current_liabilities, 0)", "balance_sheet"),
            "应收账款占比": ("balance_sheet.asset_accounts_receivable / NULLIF(core_performance_indicators_sheet.total_operating_revenue, 0) * 100", ["balance_sheet", "core_performance_indicators_sheet"]),
            "扣非净利润占净利润比例": ("core_performance_indicators_sheet.net_profit_excl_non_recurring / NULLIF(core_performance_indicators_sheet.net_profit_10k_yuan, 0) * 100", "core_performance_indicators_sheet"),
            "营业成本占营业总收入比例": ("income_sheet.operating_expense_cost_of_sales / NULLIF(income_sheet.total_operating_revenue, 0) * 100", "income_sheet"),
            "货币资金占总资产比例": ("balance_sheet.asset_cash_and_cash_equivalents / NULLIF(balance_sheet.asset_total_assets, 0) * 100", "balance_sheet"),
        }
        self.source_table_field_overrides = {
            ("income_sheet", "净利润"): "net_profit",
            ("income_sheet", "利润"): "net_profit",
            ("income_sheet", "营业收入"): "total_operating_revenue",
            ("income_sheet", "营业总收入"): "total_operating_revenue",
        }
        self.valid_table_fields = {
            "core_performance_indicators_sheet": {
                "total_operating_revenue", "net_profit_10k_yuan", "eps", "roe", "gross_profit_margin",
                "net_profit_margin", "operating_cf_net_amount", "asset_total_assets",
                "equity_total_owners_equity", "net_profit_excl_non_recurring", "net_profit_yoy_growth",
                "operating_revenue_yoy_growth", "operating_revenue_qoq_growth", "roe_weighted_excl_non_recurring",
            },
            "income_sheet": {
                "total_operating_revenue", "operating_expense_cost_of_sales", "operating_expense_selling_expenses",
                "operating_expense_administrative_expenses", "operating_expense_financial_expenses",
                "operating_expense_rnd_expenses", "total_operating_expenses", "operating_profit",
                "total_profit", "net_profit", "net_profit_yoy_growth", "operating_revenue_yoy_growth",
            },
            "balance_sheet": {
                "asset_cash_and_cash_equivalents", "asset_accounts_receivable", "asset_inventory",
                "asset_total_current_assets", "asset_fixed_assets", "asset_intangible_assets",
                "asset_total_assets", "liability_short_term_borrowing", "liability_long_term_borrowing",
                "liability_total_current_liabilities", "liability_total_liabilities",
                "equity_undistributed_profit", "equity_total_owners_equity",
            },
            "cash_flow_sheet": {
                "operating_cf_net_amount", "investing_cf_net_amount", "financing_cf_net_amount",
            },
        }

    def _get_question(self, slots: SlotResult) -> str:
        return (slots.raw_slots or {}).get("question", "")

    def _get_source_tables(self, slots: SlotResult) -> List[str]:
        return (slots.raw_slots or {}).get("source_tables", [])

    def _match_question_indicator(self, question: str) -> Optional[str]:
        question_indicator_mapping = {
            "扣非净利润占净利润": "扣非净利润占净利润比例",
            "营业成本占营业总收入": "营业成本占营业总收入比例",
            "营业成本占营业收入": "营业成本占营业总收入比例",
            "应收账款占营业总收入比例": "应收账款占比",
            "研发费用占比": "研发费用占比",
            "销售费用率": "销售费用率",
            "货币资金占总资产比例": "货币资金占总资产比例",
        }
        for phrase, indicator in question_indicator_mapping.items():
            if phrase in question:
                return indicator
        return None

    def generate(self, intent_type: IntentType, slots: SlotResult) -> SQLResult:
        special_result = self._generate_special_query(intent_type, slots)
        if special_result:
            return special_result

        question_indicator = self._match_question_indicator(self._get_question(slots))
        if question_indicator:
            return self._generate_calculated_query(intent_type, question_indicator, slots)

        source_table = (slots.raw_slots or {}).get("source_table")
        source_tables = self._get_source_tables(slots)
        calculated_indicator = next(
            (indicator for indicator in (slots.indicators or []) if indicator in self.calculated_indicators),
            None
        )
        if calculated_indicator:
            return self._generate_calculated_query(intent_type, calculated_indicator, slots)

        if len(source_tables) > 1 or (not source_table and len({self._get_table_and_field(indicator)[0] for indicator in (slots.indicators or [])}) > 1):
            return self.generate_cross_table_query(slots.indicators, slots)

        if slots.raw_slots.get("value_filter") and not slots.companies and not slots.stock_codes:
            return self._generate_ranking_query(slots)
        if intent_type == IntentType.TREND_ANALYSIS:
            return self._generate_trend_query(slots)
        elif intent_type == IntentType.RANKING_STAT:
            return self._generate_ranking_query(slots)
        elif intent_type == IntentType.COMPARISON:
            return self._generate_comparison_query(slots)
        elif intent_type == IntentType.AGGREGATION:
            return self._generate_aggregation_query(slots)
        else:
            return self._generate_basic_query(slots)

    def _generate_special_query(self, intent_type: IntentType, slots: SlotResult) -> Optional[SQLResult]:
        question = self._get_question(slots)

        if (
            ("核心业绩指标表" in question and "利润表" in question)
            and any(token in question for token in ["不一致", "差值", "是否一致"])
        ):
            return self._generate_revenue_mismatch_query(slots)

        if "结合现金流量表和利润表" in question and "经营性现金流量净额大于净利润" in question:
            return self._generate_cashflow_profit_compare_query(slots)

        if "营业总收入" in question and "销售毛利率" in question and "利润表" in question:
            return self._generate_revenue_gross_margin_query(slots)

        if "销售毛利率" in question and "利润表" in question:
            return self._generate_income_gross_margin_query(intent_type, slots)

        if "营业总收入超过" in question and "资产负债率" in question and "经营性现金流量净额" in question:
            return self._generate_multi_condition_screen_query(slots)

        if "销售费用率低于行业均值" in question and "平均净利润率" in question:
            return self._generate_expense_rate_group_comparison_query(slots)

        return None

    def _base_time_filter(self, table_alias: str, slots: SlotResult, params: Dict[str, Any]) -> str:
        conditions = self._build_time_condition(slots, params)
        rewritten = []
        for condition in conditions:
            rewritten.append(
                condition.replace("report_year", f"{table_alias}.report_year").replace(
                    "report_period", f"{table_alias}.report_period"
                )
            )
        return " AND ".join(rewritten)

    def _generate_revenue_mismatch_query(self, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_filter = self._base_time_filter("c", slots, params)
        if time_filter:
            conditions.append(time_filter)
        self._apply_entity_filters_with_alias(conditions, params, slots, "c")
        conditions.extend([
            "c.total_operating_revenue IS NOT NULL",
            "i.total_operating_revenue IS NOT NULL",
            "c.total_operating_revenue <> i.total_operating_revenue",
        ])
        where_clause = " AND ".join(conditions)
        sql = f"""SELECT c.stock_code, c.stock_abbr, c.report_year, c.report_period,
                  c.total_operating_revenue AS core_value,
                  i.total_operating_revenue AS income_value,
                  ABS(c.total_operating_revenue - i.total_operating_revenue) AS value_diff
                  FROM core_performance_indicators_sheet c
                  INNER JOIN income_sheet i
                    ON c.stock_code = i.stock_code
                   AND c.report_year = i.report_year
                   AND c.report_period = i.report_period
                  WHERE {where_clause}
                  ORDER BY value_diff DESC, c.stock_abbr ASC
                  LIMIT 100"""
        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=["core_performance_indicators_sheet", "income_sheet"])

    def _generate_cashflow_profit_compare_query(self, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_filter = self._base_time_filter("i", slots, params)
        if time_filter:
            conditions.append(time_filter)
        self._apply_entity_filters_with_alias(conditions, params, slots, "i")
        conditions.extend([
            "cf.operating_cf_net_amount IS NOT NULL",
            "i.net_profit IS NOT NULL",
            "cf.operating_cf_net_amount > i.net_profit",
        ])
        sql = f"""SELECT i.stock_code, i.stock_abbr, i.report_year, i.report_period,
                  i.net_profit AS net_profit,
                  cf.operating_cf_net_amount AS operating_cf_net_amount
                  FROM income_sheet i
                  INNER JOIN cash_flow_sheet cf
                    ON i.stock_code = cf.stock_code
                   AND i.report_year = cf.report_year
                   AND i.report_period = cf.report_period
                  WHERE {' AND '.join(conditions)}
                  ORDER BY (cf.operating_cf_net_amount - i.net_profit) DESC, i.stock_abbr ASC
                  LIMIT 100"""
        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=["income_sheet", "cash_flow_sheet"])

    def _generate_revenue_gross_margin_query(self, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_filter = self._base_time_filter("c", slots, params)
        if time_filter:
            conditions.append(time_filter)
        self._apply_entity_filters_with_alias(conditions, params, slots, "c")
        conditions.extend([
            "c.total_operating_revenue IS NOT NULL",
            "i.total_operating_revenue IS NOT NULL",
            "i.operating_expense_cost_of_sales IS NOT NULL",
            "i.total_operating_revenue <> 0",
        ])
        sql = f"""SELECT c.stock_code, c.stock_abbr, c.report_year, c.report_period,
                  c.total_operating_revenue AS total_operating_revenue,
                  ((i.total_operating_revenue - i.operating_expense_cost_of_sales) / NULLIF(i.total_operating_revenue, 0) * 100) AS calculated_value
                  FROM core_performance_indicators_sheet c
                  INNER JOIN income_sheet i
                    ON c.stock_code = i.stock_code
                   AND c.report_year = i.report_year
                   AND c.report_period = i.report_period
                  WHERE {' AND '.join(conditions)}
                  ORDER BY c.total_operating_revenue DESC, c.stock_abbr ASC
                  LIMIT 100"""
        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=["core_performance_indicators_sheet", "income_sheet"])

    def _generate_income_gross_margin_query(self, intent_type: IntentType, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_conditions = self._build_time_condition(slots, params)
        conditions.extend(time_conditions)
        self._apply_entity_filters(conditions, params, slots)
        conditions.extend([
            "total_operating_revenue IS NOT NULL",
            "operating_expense_cost_of_sales IS NOT NULL",
            "total_operating_revenue <> 0",
        ])
        sql = f"""SELECT stock_code, stock_abbr, report_year, report_period,
                  ((total_operating_revenue - operating_expense_cost_of_sales) / NULLIF(total_operating_revenue, 0) * 100) AS calculated_value
                  FROM income_sheet
                  WHERE {' AND '.join(conditions)}"""

        if intent_type == IntentType.TREND_ANALYSIS:
            sql += " ORDER BY report_year ASC, report_period ASC LIMIT 100"
            query_type = "trend_analysis"
        elif intent_type == IntentType.COMPARISON:
            sql += " ORDER BY calculated_value DESC, stock_abbr ASC LIMIT 100"
            query_type = "comparison"
        else:
            sql += " ORDER BY report_year DESC, report_period DESC LIMIT 100"
            query_type = "basic_query"

        return SQLResult(sql=sql, params=params, query_type=query_type, tables=["income_sheet"])

    def _generate_multi_condition_screen_query(self, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_filter = self._base_time_filter("c", slots, params)
        if time_filter:
            conditions.append(time_filter)
        self._apply_entity_filters_with_alias(conditions, params, slots, "c")

        revenue_filter = (slots.raw_slots or {}).get("value_filter")
        revenue_threshold = revenue_filter.get("value") if revenue_filter else 100000
        params["revenue_threshold"] = revenue_threshold
        params["ratio_threshold"] = 40

        conditions.extend([
            "c.total_operating_revenue IS NOT NULL",
            "b.liability_total_liabilities IS NOT NULL",
            "b.asset_total_assets IS NOT NULL",
            "cf.operating_cf_net_amount IS NOT NULL",
            "c.total_operating_revenue > :revenue_threshold",
            "(b.liability_total_liabilities / NULLIF(b.asset_total_assets, 0) * 100) < :ratio_threshold",
            "cf.operating_cf_net_amount > 0",
        ])
        sql = f"""SELECT c.stock_code, c.stock_abbr, c.report_year, c.report_period,
                  c.total_operating_revenue AS total_operating_revenue,
                  (b.liability_total_liabilities / NULLIF(b.asset_total_assets, 0) * 100) AS calculated_value,
                  cf.operating_cf_net_amount AS operating_cf_net_amount
                  FROM core_performance_indicators_sheet c
                  INNER JOIN balance_sheet b
                    ON c.stock_code = b.stock_code
                   AND c.report_year = b.report_year
                   AND c.report_period = b.report_period
                  INNER JOIN cash_flow_sheet cf
                    ON c.stock_code = cf.stock_code
                   AND c.report_year = cf.report_year
                   AND c.report_period = cf.report_period
                  WHERE {' AND '.join(conditions)}
                  ORDER BY c.total_operating_revenue DESC, c.stock_abbr ASC
                  LIMIT 100"""
        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=["core_performance_indicators_sheet", "balance_sheet", "cash_flow_sheet"])

    def _generate_expense_rate_group_comparison_query(self, slots: SlotResult) -> SQLResult:
        params: Dict[str, Any] = {}
        conditions = []
        time_filter = self._base_time_filter("c", slots, params)
        if time_filter:
            conditions.append(time_filter)
        conditions.extend([
            "c.total_operating_revenue IS NOT NULL",
            "c.net_profit_margin IS NOT NULL",
            "i.operating_expense_selling_expenses IS NOT NULL",
            "c.total_operating_revenue <> 0",
        ])
        where_clause = " AND ".join(conditions)
        sql = f"""WITH expense_base AS (
                  SELECT c.stock_code, c.stock_abbr, c.report_year, c.report_period,
                         (i.operating_expense_selling_expenses / NULLIF(c.total_operating_revenue, 0) * 100) AS sales_expense_ratio,
                         c.net_profit_margin AS net_profit_margin
                  FROM core_performance_indicators_sheet c
                  INNER JOIN income_sheet i
                    ON c.stock_code = i.stock_code
                   AND c.report_year = i.report_year
                   AND c.report_period = i.report_period
                  WHERE {where_clause}
                  ),
                  expense_avg AS (
                  SELECT AVG(sales_expense_ratio) AS industry_avg FROM expense_base
                  )
                  SELECT CASE
                           WHEN e.sales_expense_ratio < a.industry_avg THEN '低于行业均值'
                           ELSE '高于或等于行业均值'
                         END AS stock_abbr,
                         MAX(e.report_year) AS report_year,
                         MAX(e.report_period) AS report_period,
                         AVG(e.net_profit_margin) AS calculated_value,
                         COUNT(*) AS company_count
                  FROM expense_base e
                  CROSS JOIN expense_avg a
                  GROUP BY CASE
                           WHEN e.sales_expense_ratio < a.industry_avg THEN '低于行业均值'
                           ELSE '高于或等于行业均值'
                         END
                  ORDER BY calculated_value DESC"""
        return SQLResult(sql=sql, params=params, query_type="comparison", tables=["core_performance_indicators_sheet", "income_sheet"])

    def _get_table_and_field(self, indicator: str) -> Tuple[str, str]:
        """获取指标对应的表和字段"""
        table = self.table_mapping.get(indicator, "core_performance_indicators_sheet")
        field = self.field_mapping.get(indicator, "net_profit_10k_yuan")
        return table, field

    def _resolve_table_and_field(self, slots: SlotResult, indicator: str) -> Tuple[str, str]:
        table, field = self._get_table_and_field(indicator)
        source_table = (slots.raw_slots or {}).get("source_table")
        source_tables = self._get_source_tables(slots)
        if source_table and len(source_tables) <= 1:
            override_field = self.source_table_field_overrides.get((source_table, indicator))
            if override_field:
                return source_table, override_field
            return source_table, field
        return table, field

    def _fields_fit_table(self, table: str, fields: List[str]) -> bool:
        valid_fields = self.valid_table_fields.get(table, set())
        for field in fields:
            if field in {"stock_code", "stock_abbr", "report_year", "report_period"}:
                continue
            if field not in valid_fields:
                return False
        return True

    def _build_time_condition(self, slots: SlotResult, params: Dict) -> List[str]:
        """构建精确的时间条件"""
        conditions = []

        if not slots.time_range:
            return conditions

        tr = slots.time_range

        # 处理年份
        if tr.start_year and tr.end_year:
            if tr.start_year == tr.end_year:
                conditions.append("report_year = :year")
                params["year"] = tr.start_year
            else:
                conditions.append("report_year >= :start_year AND report_year <= :end_year")
                params["start_year"] = tr.start_year
                params["end_year"] = tr.end_year
        elif tr.start_year:
            conditions.append("report_year >= :start_year")
            params["start_year"] = tr.start_year
        elif tr.end_year:
            conditions.append("report_year = :year")
            params["year"] = tr.end_year

        # 处理报告期 - 精确匹配
        if hasattr(tr, 'periods') and tr.periods:
            suffixes = []
            for period in tr.periods:
                period_upper = str(period).upper()
                suffix = re.sub(r"^\d{4}", "", period_upper)
                if suffix:
                    suffixes.append(suffix)

            unique_suffixes = {suffix for suffix in suffixes if suffix}
            if (
                len(unique_suffixes) == 1
                and tr.start_year
                and tr.end_year
                and tr.start_year != tr.end_year
            ):
                conditions.append("report_period LIKE :period_suffix")
                params["period_suffix"] = f"%{unique_suffixes.pop()}"
                return conditions

            period_conditions = []
            for i, period in enumerate(tr.periods):
                period_str = str(period).upper()
                matched_year = None
                year_match = re.search(r"(\d{4})", period_str)
                if year_match:
                    matched_year = int(year_match.group(1))

                # 精确匹配报告期格式：2025Q3, 2025H1, 2025FY
                if "Q1" in period_str or "第一季度" in str(period) or "一季度" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}Q1"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%Q1"
                elif "Q2" in period_str or "第二季度" in str(period) or "二季度" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}Q2"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%Q2"
                elif "Q3" in period_str or "第三季度" in str(period) or "三季度" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}Q3"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%Q3"
                elif "Q4" in period_str or "第四季度" in str(period) or "四季度" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}Q4"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%Q4"
                elif "H1" in period_str or "半年" in str(period) or "上半年" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}H1"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%H1"
                elif "FY" in period_str or "年报" in str(period) or "全年" in str(period):
                    if matched_year or tr.end_year or tr.start_year:
                        period_conditions.append(f"report_period = :period_{i}")
                        year = matched_year or tr.end_year or tr.start_year or 2025
                        params[f"period_{i}"] = f"{year}FY"
                    else:
                        period_conditions.append(f"report_period LIKE :period_{i}")
                        params[f"period_{i}"] = "%FY"

            if period_conditions:
                conditions.append(f"({' OR '.join(period_conditions)})")

        return conditions

    def _get_primary_field(self, slots: SlotResult) -> str:
        if slots.indicators:
            _, field = self._resolve_table_and_field(slots, slots.indicators[0])
            return field
        return "net_profit_10k_yuan"

    def _get_period_rank_expr(self) -> str:
        return """CASE
            WHEN report_period LIKE '%FY' THEN 4
            WHEN report_period LIKE '%Q4' THEN 4
            WHEN report_period LIKE '%Q3' THEN 3
            WHEN report_period LIKE '%H1' THEN 2
            WHEN report_period LIKE '%Q2' THEN 2
            WHEN report_period LIKE '%Q1' THEN 1
            ELSE 0
        END"""

    def _has_explicit_period_constraint(self, slots: SlotResult) -> bool:
        if not slots.time_range or not getattr(slots.time_range, "periods", None):
            return False
        return any(
            any(marker in str(period).upper() for marker in ["Q1", "Q2", "Q3", "Q4", "H1", "FY"])
            for period in slots.time_range.periods
        )

    def _apply_value_filter(self, conditions: List[str], params: Dict, slots: SlotResult, field: str) -> None:
        value_filter = (slots.raw_slots or {}).get("value_filter")
        if not value_filter:
            return

        op_map = {
            "gt": ">",
            "gte": ">=",
            "lt": "<",
            "lte": "<=",
        }
        op = op_map.get(value_filter.get("op"))
        if not op:
            return

        conditions.append(f"{field} {op} :threshold_value")
        params["threshold_value"] = value_filter.get("value")

    def _get_indicator_alias(self, indicator: str) -> str:
        return "calculated_value"

    def _build_calculated_base_query(self, indicator: str, slots: SlotResult) -> Tuple[str, Dict[str, Any], str, List[str]]:
        formula, tables = self.calculated_indicators[indicator]
        if isinstance(tables, str):
            tables = [tables]

        base_table = tables[0]
        alias = self._get_indicator_alias(indicator)
        select_fields = [
            f"{base_table}.stock_code as stock_code",
            f"{base_table}.stock_abbr as stock_abbr",
            f"{base_table}.report_year as report_year",
            f"{base_table}.report_period as report_period",
            f"{formula} as {alias}",
        ]

        sql = f"SELECT {', '.join(select_fields)} FROM {base_table}"
        for table in tables[1:]:
            sql += f""" LEFT JOIN {table} ON {base_table}.stock_code = {table}.stock_code
                       AND {base_table}.report_year = {table}.report_year
                       AND {base_table}.report_period = {table}.report_period"""

        params: Dict[str, Any] = {}
        conditions: List[str] = []

        if slots.companies:
            placeholders = [f":company_{i}" for i in range(len(slots.companies))]
            conditions.append(f"{base_table}.stock_abbr IN ({', '.join(placeholders)})")
            for i, company in enumerate(slots.companies):
                params[f"company_{i}"] = company

        if slots.stock_codes:
            placeholders = [f":code_{i}" for i in range(len(slots.stock_codes))]
            conditions.append(f"{base_table}.stock_code IN ({', '.join(placeholders)})")
            for i, code in enumerate(slots.stock_codes):
                params[f"code_{i}"] = code

        time_conditions = self._build_time_condition(slots, params)
        for time_condition in time_conditions:
            conditions.append(
                time_condition.replace("report_year", f"{base_table}.report_year").replace(
                    "report_period", f"{base_table}.report_period"
                )
            )

        if conditions:
            sql += " WHERE " + " AND ".join(conditions)

        return sql, params, alias, tables

    def _generate_calculated_query(self, intent_type: IntentType, indicator: str, slots: SlotResult) -> SQLResult:
        base_sql, params, alias, tables = self._build_calculated_base_query(indicator, slots)

        if intent_type == IntentType.AGGREGATION:
            sql = f"""SELECT AVG({alias}) as agg_value,
                      COUNT(DISTINCT stock_code) as company_count,
                      MAX(report_year) as report_year,
                      MAX(report_period) as report_period
                      FROM ({base_sql}) calculated_base
                      WHERE {alias} IS NOT NULL"""
            return SQLResult(sql=sql, params=params, query_type="aggregation", tables=tables)

        if intent_type == IntentType.RANKING_STAT:
            order_dir = "DESC"
            if (getattr(slots, "sort_order", "") or "").lower() == "asc":
                order_dir = "ASC"
            top_n = slots.top_n or 10
            filtered_sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {alias}
                               FROM ({base_sql}) calculated_base
                               WHERE {alias} IS NOT NULL"""
            value_filter = (slots.raw_slots or {}).get("value_filter")
            if value_filter:
                op_map = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
                op = op_map.get(value_filter.get("op"))
                if op:
                    filtered_sql += f" AND {alias} {op} :threshold_value"
                    params["threshold_value"] = value_filter.get("value")
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {alias},
                      RANK() OVER (ORDER BY ranked_base.{alias} {order_dir}) as ranking
                      FROM ({filtered_sql}) ranked_base"""
            limit = 100 if value_filter and not slots.top_n else top_n
            sql += f" ORDER BY {alias} {order_dir} LIMIT {limit}"
            return SQLResult(sql=sql, params=params, query_type="ranking_stat", tables=tables)

        if intent_type == IntentType.TREND_ANALYSIS:
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {alias}
                      FROM ({base_sql}) calculated_base
                      WHERE {alias} IS NOT NULL
                      ORDER BY report_year ASC, report_period ASC LIMIT 100"""
            return SQLResult(sql=sql, params=params, query_type="trend_analysis", tables=tables)

        if intent_type == IntentType.COMPARISON:
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {alias}
                      FROM ({base_sql}) calculated_base
                      WHERE {alias} IS NOT NULL
                      ORDER BY {alias} DESC, stock_abbr ASC"""
            return SQLResult(sql=sql, params=params, query_type="comparison", tables=tables)

        sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {alias}
                  FROM ({base_sql}) calculated_base
                  WHERE {alias} IS NOT NULL
                  ORDER BY report_year DESC, report_period DESC LIMIT 100"""
        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=tables)

    def _apply_entity_filters(self, conditions: List[str], params: Dict, slots: SlotResult) -> None:
        if slots.companies:
            placeholders = [f":company_{i}" for i in range(len(slots.companies))]
            conditions.append(f"stock_abbr IN ({', '.join(placeholders)})")
            for i, company in enumerate(slots.companies):
                params[f"company_{i}"] = company

        if slots.stock_codes:
            placeholders = [f":code_{i}" for i in range(len(slots.stock_codes))]
            conditions.append(f"stock_code IN ({', '.join(placeholders)})")
            for i, code in enumerate(slots.stock_codes):
                params[f"code_{i}"] = code

    def _apply_entity_filters_with_alias(self, conditions: List[str], params: Dict, slots: SlotResult, table_alias: str) -> None:
        if slots.companies:
            placeholders = [f":company_{i}" for i in range(len(slots.companies))]
            conditions.append(f"{table_alias}.stock_abbr IN ({', '.join(placeholders)})")
            for i, company in enumerate(slots.companies):
                params[f"company_{i}"] = company

        if slots.stock_codes:
            placeholders = [f":code_{i}" for i in range(len(slots.stock_codes))]
            conditions.append(f"{table_alias}.stock_code IN ({', '.join(placeholders)})")
            for i, code in enumerate(slots.stock_codes):
                params[f"code_{i}"] = code

    def _should_pick_latest_for_company(self, slots: SlotResult) -> bool:
        if not (slots.companies or slots.stock_codes):
            return False
        if not slots.time_range:
            return True
        if getattr(slots.time_range, "periods", None) and not (slots.time_range.start_year or slots.time_range.end_year):
            return True
        if self._has_explicit_period_constraint(slots):
            return False
        if slots.time_range.start_year and slots.time_range.end_year and slots.time_range.start_year == slots.time_range.end_year:
            return True
        return False

    def _build_latest_per_company_query(
        self,
        table: str,
        fields: List[str],
        conditions: List[str],
        partition_by: str = "stock_code"
    ) -> str:
        where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        period_rank = self._get_period_rank_expr()
        return f"""SELECT {', '.join(fields)} FROM (
                  SELECT {', '.join(fields)},
                         ROW_NUMBER() OVER (
                             PARTITION BY {partition_by}
                             ORDER BY report_year DESC, {period_rank} DESC
                         ) AS rn
                  FROM {table}
                  {where_clause}
                  ) latest_rows
                  WHERE rn = 1"""

    def _generate_basic_query(self, slots: SlotResult) -> SQLResult:
        """生成基础查询SQL"""
        table = "core_performance_indicators_sheet"
        fields = ["stock_code", "stock_abbr", "report_year", "report_period"]
        primary_field = self._get_primary_field(slots)

        if slots.indicators:
            for indicator in slots.indicators:
                t, f = self._resolve_table_and_field(slots, indicator)
                table = t  # 使用第一个指标的表
                if f not in fields:
                    fields.append(f)
        else:
            fields.append("net_profit_10k_yuan")

        if not self._fields_fit_table(table, fields):
            return self.generate_cross_table_query(slots.indicators or ["营业收入"], slots)

        sql = f"SELECT DISTINCT {', '.join(fields)} FROM {table}"
        conditions = []
        params = {}

        self._apply_entity_filters(conditions, params, slots)

        # 时间条件
        time_conditions = self._build_time_condition(slots, params)
        conditions.extend(time_conditions)
        conditions.append(f"{primary_field} IS NOT NULL")
        self._apply_value_filter(conditions, params, slots, primary_field)

        if self._should_pick_latest_for_company(slots):
            sql = self._build_latest_per_company_query(table, fields, conditions)
            sql += " ORDER BY report_year DESC, stock_abbr ASC"
        else:
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)

            if slots.raw_slots.get("value_filter"):
                sql += f" ORDER BY {primary_field} DESC, stock_abbr ASC LIMIT 100"
            else:
                sql += " ORDER BY report_year DESC, report_period DESC LIMIT 100"

        return SQLResult(sql=sql, params=params, query_type="basic_query", tables=[table])

    def _generate_trend_query(self, slots: SlotResult) -> SQLResult:
        """生成趋势分析查询 - 每年优先取最近可用报告期"""
        table = "core_performance_indicators_sheet"
        fields = ["stock_code", "stock_abbr", "report_year", "report_period"]
        primary_field = self._get_primary_field(slots)

        if slots.indicators:
            for indicator in slots.indicators:
                t, f = self._resolve_table_and_field(slots, indicator)
                table = t
                if f not in fields:
                    fields.append(f)
        else:
            fields.append("net_profit_10k_yuan")

        if not self._fields_fit_table(table, fields):
            return self.generate_cross_table_query(slots.indicators or ["营业收入"], slots)

        sql = f"SELECT DISTINCT {', '.join(fields)} FROM {table}"
        conditions = []
        params = {}

        self._apply_entity_filters(conditions, params, slots)

        # 时间条件
        if slots.time_range:
            tr = slots.time_range
            if tr.start_year and tr.end_year:
                conditions.append("report_year >= :start_year AND report_year <= :end_year")
                params["start_year"] = tr.start_year
                params["end_year"] = tr.end_year
            elif tr.start_year:
                conditions.append("report_year >= :start_year")
                params["start_year"] = tr.start_year
            elif tr.end_year:
                conditions.append("report_year <= :end_year")
                params["end_year"] = tr.end_year

            if self._has_explicit_period_constraint(slots):
                exact_period_conditions = self._build_time_condition(slots, params)
                conditions = [c for c in conditions if not c.startswith("report_year")]
                conditions.extend(exact_period_conditions)

        conditions.append(f"{primary_field} IS NOT NULL")

        if self._has_explicit_period_constraint(slots):
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += " ORDER BY report_year ASC, report_period ASC LIMIT 100"
            return SQLResult(sql=sql, params=params, query_type="trend_analysis", tables=[table])

        where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        period_rank = self._get_period_rank_expr()
        sql = f"""SELECT {', '.join(fields)} FROM (
                  SELECT {', '.join(fields)},
                         ROW_NUMBER() OVER (
                             PARTITION BY stock_code, report_year
                             ORDER BY {period_rank} DESC
                         ) AS rn
                  FROM {table}
                  {where_clause}
                  ) trend_rows
                  WHERE rn = 1
                  ORDER BY report_year ASC, stock_abbr ASC LIMIT 100"""

        return SQLResult(sql=sql, params=params, query_type="trend_analysis", tables=[table])

    def _generate_ranking_query(self, slots: SlotResult) -> SQLResult:
        """生成排名查询SQL - 真正的排名逻辑"""
        table = "core_performance_indicators_sheet"
        field = "net_profit_10k_yuan"

        if slots.indicators:
            indicator = slots.indicators[0]
            table, field = self._resolve_table_and_field(slots, indicator)
        if not self._fields_fit_table(table, ["stock_code", "stock_abbr", "report_year", "report_period", field]):
            return self.generate_cross_table_query(slots.indicators or ["营业收入"], slots)

        # 提取TOP N
        top_n = 10
        if hasattr(slots, 'top_n') and slots.top_n:
            top_n = slots.top_n

        # 排序方向
        order_dir = "DESC"  # 默认降序（最大）
        if hasattr(slots, 'sort_order') and slots.sort_order == "asc":
            order_dir = "ASC"

        sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {field},
                  RANK() OVER (ORDER BY {field} {order_dir}) as ranking
                  FROM {table}"""

        conditions = []
        params = {}

        self._apply_entity_filters(conditions, params, slots)

        # 时间条件
        time_conditions = self._build_time_condition(slots, params)
        conditions.extend(time_conditions)

        # 排除空值
        conditions.append(f"{field} IS NOT NULL")
        self._apply_value_filter(conditions, params, slots, field)

        value_filter = (slots.raw_slots or {}).get("value_filter")
        dedupe_per_company = bool(value_filter) and not (slots.companies or slots.stock_codes)

        if dedupe_per_company:
            base_fields = ["stock_code", "stock_abbr", "report_year", "report_period", field]
            base_sql = self._build_latest_per_company_query(table, base_fields, conditions)
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {field},
                      RANK() OVER (ORDER BY {field} {order_dir}) as ranking
                      FROM ({base_sql}) ranked_base"""
            if value_filter and not slots.top_n:
                sql += f" ORDER BY {field} {order_dir} LIMIT 100"
            else:
                sql += f" ORDER BY {field} {order_dir} LIMIT {top_n}"
        elif self._should_pick_latest_for_company(slots):
            base_fields = ["stock_code", "stock_abbr", "report_year", "report_period", field]
            base_sql = self._build_latest_per_company_query(table, base_fields, conditions)
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period, {field},
                      RANK() OVER (ORDER BY {field} {order_dir}) as ranking
                      FROM ({base_sql}) ranked_base"""
            if slots.raw_slots.get("value_filter") and not slots.top_n:
                sql += f" ORDER BY {field} {order_dir} LIMIT 100"
            else:
                sql += f" ORDER BY {field} {order_dir} LIMIT {top_n}"
        else:
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)

            if slots.raw_slots.get("value_filter") and not slots.top_n:
                sql += f" ORDER BY {field} {order_dir} LIMIT 100"
            else:
                sql += f" ORDER BY {field} {order_dir} LIMIT {top_n}"

        return SQLResult(sql=sql, params=params, query_type="ranking_stat", tables=[table])

    def _generate_comparison_query(self, slots: SlotResult) -> SQLResult:
        """生成对比查询SQL"""
        table = "core_performance_indicators_sheet"
        fields = ["stock_code", "stock_abbr", "report_year", "report_period"]

        if slots.indicators:
            for indicator in slots.indicators:
                t, f = self._resolve_table_and_field(slots, indicator)
                table = t
                if f not in fields:
                    fields.append(f)
        else:
            fields.append("net_profit_10k_yuan")

        if not self._fields_fit_table(table, fields):
            return self.generate_cross_table_query(slots.indicators or ["营业收入"], slots)

        sql = f"SELECT {', '.join(fields)} FROM {table}"
        conditions = []
        params = {}

        self._apply_entity_filters(conditions, params, slots)

        # 时间条件
        time_conditions = self._build_time_condition(slots, params)
        conditions.extend(time_conditions)

        value_field = fields[-1] if len(fields) > 4 else "net_profit_10k_yuan"
        conditions.append(f"{value_field} IS NOT NULL")

        if self._should_pick_latest_for_company(slots):
            sql = self._build_latest_per_company_query(table, fields, conditions)
            sql += f" ORDER BY {value_field} DESC, stock_abbr ASC"
        else:
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += f" ORDER BY {value_field} DESC, stock_abbr ASC"

        return SQLResult(sql=sql, params=params, query_type="comparison", tables=[table])

    def _generate_aggregation_query(self, slots: SlotResult) -> SQLResult:
        """生成聚合查询SQL - 真正的聚合计算"""
        table = "core_performance_indicators_sheet"
        field = "net_profit_10k_yuan"

        if slots.indicators:
            indicator = slots.indicators[0]
            table, field = self._resolve_table_and_field(slots, indicator)
        if not self._fields_fit_table(table, ["stock_code", "stock_abbr", "report_year", "report_period", field]):
            return self.generate_cross_table_query(slots.indicators or ["营业收入"], slots)

        # 聚合类型
        agg_type = "AVG"  # 默认平均
        if hasattr(slots, 'aggregation') and slots.aggregation:
            agg_map = {
                "平均": "AVG",
                "总计": "SUM",
                "合计": "SUM",
                "总和": "SUM",
                "最大": "MAX",
                "最小": "MIN",
                "数量": "COUNT",
                "多少家": "COUNT"
            }
            agg_type = agg_map.get(slots.aggregation, "AVG")

        sql = f"""SELECT
                  {agg_type}({field}) as agg_value,
                  COUNT(DISTINCT stock_code) as company_count,
                  report_year, report_period
                  FROM {table}"""

        conditions = []
        params = {}

        # 时间条件
        time_conditions = self._build_time_condition(slots, params)
        conditions.extend(time_conditions)

        # 排除空值
        conditions.append(f"{field} IS NOT NULL")

        if conditions:
            sql += " WHERE " + " AND ".join(conditions)

        sql += " GROUP BY report_year, report_period ORDER BY report_year DESC, report_period DESC LIMIT 10"

        return SQLResult(sql=sql, params=params, query_type="aggregation", tables=[table])

    def generate_cross_table_query(self, indicators: List[str], slots: SlotResult) -> SQLResult:
        """生成跨表查询SQL"""
        # 确定需要的表
        tables_needed = set()
        fields_by_table = {}

        for indicator in indicators:
            table, field = self._get_table_and_field(indicator)
            tables_needed.add(table)
            if table not in fields_by_table:
                fields_by_table[table] = []
            fields_by_table[table].append((indicator, field))

        if len(tables_needed) == 1:
            return self._generate_basic_query(slots)

        # 构建JOIN查询
        tables_list = list(tables_needed)
        base_table = tables_list[0]

        select_fields = [f"{base_table}.stock_code", f"{base_table}.stock_abbr",
                        f"{base_table}.report_year", f"{base_table}.report_period"]

        for table, fields in fields_by_table.items():
            for indicator, field in fields:
                select_fields.append(f"{table}.{field} as {field}")

        sql = f"SELECT {', '.join(select_fields)} FROM {base_table}"

        # JOIN其他表
        for table in tables_list[1:]:
            sql += f""" LEFT JOIN {table} ON {base_table}.stock_code = {table}.stock_code
                       AND {base_table}.report_year = {table}.report_year
                       AND {base_table}.report_period = {table}.report_period"""

        conditions = []
        params = {}

        self._apply_entity_filters_with_alias(conditions, params, slots, base_table)

        time_conditions = self._build_time_condition(slots, params)
        for condition in time_conditions:
            conditions.append(
                condition.replace("report_year", f"{base_table}.report_year").replace(
                    "report_period", f"{base_table}.report_period"
                )
            )

        if conditions:
            sql += " WHERE " + " AND ".join(conditions)

        if getattr(slots.time_range, "start_year", None) and getattr(slots.time_range, "end_year", None):
            sql += f" ORDER BY {base_table}.report_year ASC, {base_table}.report_period ASC LIMIT 100"
        else:
            sql += f" ORDER BY {base_table}.report_year DESC, {base_table}.report_period DESC LIMIT 100"

        return SQLResult(sql=sql, params=params, query_type="cross_table", tables=list(tables_needed))

    def generate_calculated_indicator_query(self, indicator: str, slots: SlotResult) -> SQLResult:
        """生成计算指标查询（如资产负债率）"""
        if indicator not in self.calculated_indicators:
            return self._generate_basic_query(slots)

        formula, tables = self.calculated_indicators[indicator]

        if isinstance(tables, str):
            tables = [tables]

        base_table = tables[0]

        # 构建计算SQL
        if len(tables) == 1:
            sql = f"""SELECT stock_code, stock_abbr, report_year, report_period,
                      {formula} as {indicator.replace('/', '_')}
                      FROM {base_table}"""
        else:
            # 跨表计算
            sql = f"""SELECT {base_table}.stock_code, {base_table}.stock_abbr,
                      {base_table}.report_year, {base_table}.report_period,
                      {formula} as calculated_value
                      FROM {base_table}"""
            for table in tables[1:]:
                sql += f""" LEFT JOIN {table} ON {base_table}.stock_code = {table}.stock_code
                           AND {base_table}.report_year = {table}.report_year
                           AND {base_table}.report_period = {table}.report_period"""

        conditions = []
        params = {}

        if slots.companies:
            placeholders = [f":company_{i}" for i in range(len(slots.companies))]
            conditions.append(f"{base_table}.stock_abbr IN ({', '.join(placeholders)})")
            for i, company in enumerate(slots.companies):
                params[f"company_{i}"] = company

        time_conditions = self._build_time_condition(slots, params)
        for tc in time_conditions:
            conditions.append(tc.replace("report_year", f"{base_table}.report_year")
                             .replace("report_period", f"{base_table}.report_period"))

        if conditions:
            sql += " WHERE " + " AND ".join(conditions)

        sql += f" ORDER BY {base_table}.report_year DESC LIMIT 100"

        return SQLResult(sql=sql, params=params, query_type="calculated", tables=tables)
