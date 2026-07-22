from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import re
import time
from decimal import Decimal

from loguru import logger

from app.services.nl2sql.intent_recognizer import IntentRecognizer, IntentType, IntentResult
from app.services.nl2sql.slot_extractor import SlotExtractor, SlotResult, TimeRange
from app.services.nl2sql.sql_generator import SQLGenerator, SQLResult
from app.services.nl2sql.sql_validator import SQLValidator, ValidationResult
from app.services.nl2sql.result_interpreter import ResultInterpreter, InterpretationResult
from app.services.nl2sql.llm_nl2sql import LLMNL2SQLService
from app.services.visualization.chart_generator import ChartGenerator, ChartType, ChartResult
from app.db.database import get_db_context
from app.core.config import settings
from sqlalchemy import text


@dataclass
class ConversationContext:
    session_id: str
    history: List[Dict] = field(default_factory=list)
    current_company: Optional[str] = None
    current_companies: List[str] = field(default_factory=list)
    current_stock_code: Optional[str] = None
    current_year: Optional[int] = None
    current_period: Optional[str] = None
    current_indicators: List[str] = field(default_factory=list)
    is_follow_up: bool = False  # 标记是否为追问


@dataclass
class QueryResult:
    question_id: str
    question: str
    intent: IntentType
    slots: SlotResult
    sql: str
    sql_params: Dict
    data: List[Dict]
    interpretation: InterpretationResult
    chart_result: Optional[ChartResult]
    success: bool
    error_message: Optional[str] = None
    clarification_needed: bool = False
    clarification_question: Optional[str] = None


class QueryAgent:
    def __init__(self, output_dir: str = "result"):
        self.output_dir = output_dir  # 保存输出目录
        self.intent_recognizer = IntentRecognizer()
        self.slot_extractor = SlotExtractor()
        self.sql_generator = SQLGenerator()
        self.sql_validator = SQLValidator()
        self.result_interpreter = ResultInterpreter()
        self.chart_generator = ChartGenerator(output_dir)

        if settings.DEEPSEEK_API_KEY:
            self.llm_nl2sql = LLMNL2SQLService(settings.DEEPSEEK_API_KEY)
            logger.info("LLM增强NL2SQL已启用")
        else:
            self.llm_nl2sql = None
            logger.warning("LLM增强NL2SQL未启用，使用规则匹配")

        self.contexts: Dict[str, ConversationContext] = {}

        # 完整的指标映射（修复利润总额等错误映射）
        self.indicator_mapping = {
            # 核心业绩指标
            "营业收入": ("total_operating_revenue", "core_performance_indicators_sheet"),
            "营收": ("total_operating_revenue", "core_performance_indicators_sheet"),
            "收入": ("total_operating_revenue", "core_performance_indicators_sheet"),
            "营业总收入": ("total_operating_revenue", "core_performance_indicators_sheet"),
            "净利润": ("net_profit_10k_yuan", "core_performance_indicators_sheet"),
            "扣非净利润": ("net_profit_excl_non_recurring", "core_performance_indicators_sheet"),
            "每股收益": ("eps", "core_performance_indicators_sheet"),
            "EPS": ("eps", "core_performance_indicators_sheet"),
            "净资产收益率": ("roe", "core_performance_indicators_sheet"),
            "ROE": ("roe", "core_performance_indicators_sheet"),
            "收益率": ("roe", "core_performance_indicators_sheet"),
            "毛利率": ("gross_profit_margin", "core_performance_indicators_sheet"),
            "销售毛利率": ("gross_profit_margin", "core_performance_indicators_sheet"),
            "净利率": ("net_profit_margin", "core_performance_indicators_sheet"),
            "销售净利率": ("net_profit_margin", "core_performance_indicators_sheet"),
            "总资产": ("asset_total_assets", "core_performance_indicators_sheet"),
            "净资产": ("equity_total_owners_equity", "core_performance_indicators_sheet"),
            "经营现金流": ("operating_cf_net_amount", "core_performance_indicators_sheet"),
            "营业收入同比增长率": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "营业总收入同比增长率": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "营业收入同比增长": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "营业总收入同比增长": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "营收同比增长率": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "营收同比增长": ("operating_revenue_yoy_growth", "core_performance_indicators_sheet"),
            "净利润同比增长率": ("net_profit_yoy_growth", "core_performance_indicators_sheet"),
            "净利润同比增长": ("net_profit_yoy_growth", "core_performance_indicators_sheet"),
            "净利润环比增长率": ("net_profit_qoq_growth", "core_performance_indicators_sheet"),
            "净利润环比增长": ("net_profit_qoq_growth", "core_performance_indicators_sheet"),

            # 利润表指标（修复：利润总额应该从income_sheet取）
            "利润总额": ("total_profit", "income_sheet"),
            "营业成本": ("operating_expense_cost_of_sales", "income_sheet"),
            "营业总成本": ("total_operating_expenses", "income_sheet"),
            "销售费用": ("operating_expense_selling_expenses", "income_sheet"),
            "管理费用": ("operating_expense_administrative_expenses", "income_sheet"),
            "研发费用": ("operating_expense_rnd_expenses", "income_sheet"),
            "财务费用": ("operating_expense_financial_expenses", "income_sheet"),
            "营业利润": ("operating_profit", "income_sheet"),

            # 资产负债表指标
            "存货": ("asset_inventory", "balance_sheet"),
            "应收账款": ("asset_accounts_receivable", "balance_sheet"),
            "货币资金": ("asset_cash_and_cash_equivalents", "balance_sheet"),
            "流动资产": ("asset_total_current_assets", "balance_sheet"),
            "流动负债": ("liability_total_current_liabilities", "balance_sheet"),
            "负债总额": ("liability_total_liabilities", "balance_sheet"),
            "短期借款": ("liability_short_term_borrowing", "balance_sheet"),
            "未分配利润": ("equity_undistributed_profit", "balance_sheet"),

            # 现金流量表指标
            "经营性现金流量净额": ("operating_cf_net_amount", "cash_flow_sheet"),
            "投资性现金流量净额": ("investing_cf_net_amount", "cash_flow_sheet"),
            "筹资性现金流量净额": ("financing_cf_net_amount", "cash_flow_sheet"),
        }

        self.compare_keywords = ["对比", "比较", "相比", "高于", "低于", "优于", "差异"]
        self.trend_keywords = ["趋势", "变化", "走势", "历年", "近几年", "近三年", "近五年", "可视化", "绘图", "画图"]

    def process_query(
        self,
        question: str,
        question_id: str = "Q",
        session_id: str = "default",
        context: Dict = None
    ) -> QueryResult:
        logger.info(f"处理问题 [{question_id}]: {question}")

        conv_context = self._get_or_create_context(session_id)

        # 判断是否为追问（问题很短且没有明确主体）
        is_follow_up = self._is_follow_up_question(question)
        conv_context.is_follow_up = is_follow_up

        llm_context = self._build_llm_context(conv_context)

        if self.llm_nl2sql:
            llm_result = self.llm_nl2sql.understand_query(question, llm_context)
            logger.info(f"LLM理解: 意图={llm_result.intent_type.value}, 置信度={llm_result.confidence:.2f}")
            logger.info(f"LLM提取: 公司={llm_result.companies}, 指标={llm_result.indicators}")
            logger.info(f"LLM时间: {llm_result.time_info}")
            logger.info(f"LLM需要澄清: {llm_result.needs_clarification}")

            rule_intent_result = self.intent_recognizer.recognize(question)
            intent_type = llm_result.intent_type
            slots = self._convert_llm_result_to_slots(llm_result, conv_context, question)
            rule_slots = self.slot_extractor.extract(question)
            slots = self._merge_rule_slots(slots, rule_slots, question)
            slots = self._normalize_time_slots(slots, question)
            intent_type = self._resolve_intent(intent_type, rule_intent_result.intent_type, slots, question)
            logger.info(f"转换后slots: companies={slots.companies}, time_range={slots.time_range}")

            if llm_result.needs_clarification and self._needs_clarification_after_merge(slots, question):
                return QueryResult(
                    question_id=question_id,
                    question=question,
                    intent=intent_type,
                    slots=slots,
                    sql="",
                    sql_params={},
                    data=[],
                    interpretation=InterpretationResult(summary=llm_result.clarification_question or ""),
                    chart_result=None,
                    success=False,
                    clarification_needed=True,
                    clarification_question=llm_result.clarification_question
                )
        else:
            intent_result = self.intent_recognizer.recognize(question)
            intent_type = intent_result.intent_type
            slots = self.slot_extractor.extract(question)
            slots = self._normalize_time_slots(slots, question)
            intent_type = self._resolve_intent(intent_type, intent_result.intent_type, slots, question)

            # 只有在追问时才使用上下文补充
            if is_follow_up and not self._is_industry_wide_question(question):
                slots = self._enrich_slots_from_context(slots, conv_context)

        try:
            sql_result = self.sql_generator.generate(intent_type, slots)
            logger.info(f"生成SQL: {sql_result.sql}")

            validation = self.sql_validator.validate(sql_result.sql)
            if not validation.is_valid:
                logger.warning(f"SQL校验失败: {validation.errors}")

            data = self._execute_sql(sql_result.sql, sql_result.params)
            logger.info(f"查询结果: {len(data)} 条记录")
            data = self._backfill_yoy_if_needed(data, slots, question)

            if self._should_retry_with_rule(question, slots, data):
                fallback_intent, fallback_slots = self._build_rule_fallback(question, conv_context, is_follow_up)
                fallback_sql_result = self.sql_generator.generate(fallback_intent, fallback_slots)
                fallback_data = self._execute_sql(fallback_sql_result.sql, fallback_sql_result.params)
                if fallback_data:
                    logger.info("LLM链路结果不足，已回退到规则链路")
                    intent_type = fallback_intent
                    slots = fallback_slots
                    sql_result = fallback_sql_result
                    data = fallback_data

            interpretation = self.result_interpreter.interpret(
                data=data,
                query_type=sql_result.query_type,
                indicators=slots.indicators,
                question=question
            )

            chart_result = None
            if self._should_generate_chart(question, intent_type, data):
                chart_type = self._determine_chart_type(question, intent_type)
                chart_result = self.chart_generator.generate(
                    data=data,
                    chart_type=chart_type,
                    title=self._generate_chart_title(question, slots),
                    x_field=self._get_chart_x_field(intent_type, data),
                    y_fields=self._get_chart_y_fields(slots, data),
                    label_field=self._get_chart_label_field(intent_type, data),
                    question_id=question_id
                )

            # 更新上下文（只在有明确信息时更新）
            if slots.companies or slots.stock_codes:
                self._update_context(conv_context, slots, data)

            return QueryResult(
                question_id=question_id,
                question=question,
                intent=intent_type,
                slots=slots,
                sql=sql_result.sql,
                sql_params=sql_result.params,
                data=data,
                interpretation=interpretation,
                chart_result=chart_result,
                success=True
            )

        except Exception as e:
            logger.error(f"查询处理失败: {e}")
            return QueryResult(
                question_id=question_id,
                question=question,
                intent=intent_type,
                slots=slots,
                sql="",
                sql_params={},
                data=[],
                interpretation=InterpretationResult(summary=f"查询失败: {str(e)}"),
                chart_result=None,
                success=False,
                error_message=str(e)
            )

    def _is_follow_up_question(self, question: str) -> bool:
        """判断是否为追问（需要使用上下文）"""
        # 追问特征：问题很短，或者以特定词开头
        follow_up_patterns = [
            r'^2\d{3}年',  # 以年份开头
            r'^第[一二三四]季度',
            r'^Q[1-4]',
            r'^同比',
            r'^环比',
            r'^为什么',
            r'^原因',
            r'^绘制',
            r'^画',
        ]

        # 问题很短（少于10个字符）且没有公司名
        if len(question) < 15:
            # 检查是否包含公司名或股票代码
            has_company = bool(re.search(r'[一-龥]{2,}(药业|制药|医药|集团|股份)', question))
            has_stock_code = bool(re.search(r'\d{6}', question))
            if not has_company and not has_stock_code:
                return True

        for pattern in follow_up_patterns:
            if re.match(pattern, question):
                return True

        return False

    def _merge_rule_slots(self, llm_slots: SlotResult, rule_slots: SlotResult, question: str) -> SlotResult:
        llm_slots.companies = self._merge_simple_values(rule_slots.companies, llm_slots.companies)
        llm_slots.stock_codes = self._merge_simple_values(rule_slots.stock_codes, llm_slots.stock_codes)
        llm_slots.indicators = self._merge_indicator_values(rule_slots.indicators, llm_slots.indicators)
        llm_slots.indicator_fields = self._build_indicator_fields(llm_slots.indicators)

        if (
            not llm_slots.time_range
            or (
                not llm_slots.time_range.start_year
                and not llm_slots.time_range.end_year
                and not llm_slots.time_range.periods
            )
        ) and rule_slots.time_range:
            llm_slots.time_range = rule_slots.time_range
        elif rule_slots.time_range and self._should_prefer_rule_time(question, llm_slots.time_range, rule_slots.time_range):
            llm_slots.time_range = rule_slots.time_range

        if not llm_slots.top_n and rule_slots.top_n:
            llm_slots.top_n = rule_slots.top_n
        if not llm_slots.sort_by and rule_slots.sort_by:
            llm_slots.sort_by = rule_slots.sort_by
        if not llm_slots.sort_order and rule_slots.sort_order:
            llm_slots.sort_order = rule_slots.sort_order
        if not llm_slots.aggregation and rule_slots.aggregation:
            llm_slots.aggregation = rule_slots.aggregation
        if not llm_slots.comparison_type and rule_slots.comparison_type:
            llm_slots.comparison_type = rule_slots.comparison_type
        if rule_slots.raw_slots:
            llm_slots.raw_slots = {**rule_slots.raw_slots, **(llm_slots.raw_slots or {})}

        llm_slots.missing_slots = self._recalculate_missing_slots(llm_slots, question)
        return llm_slots

    def _should_prefer_rule_time(self, question: str, llm_time: Optional[TimeRange], rule_time: Optional[TimeRange]) -> bool:
        if not llm_time or not rule_time:
            return False

        q = question or ""
        relative_patterns = [
            "近几年", "近两年", "近三年", "近四年", "近五年",
            "最近几年", "去年", "前年", "今年"
        ]
        if any(token in q for token in relative_patterns):
            return True

        explicit_range = bool(re.search(r"\d{4}\s*[-至到]\s*\d{4}\s*年", q))
        if explicit_range:
            return False

        llm_start, llm_end = llm_time.start_year, llm_time.end_year
        rule_start, rule_end = rule_time.start_year, rule_time.end_year
        if llm_start and llm_end and rule_start and rule_end:
            if abs(llm_start - rule_start) >= 1 or abs(llm_end - rule_end) >= 1:
                return True
        return False

    def _merge_simple_values(self, preferred: List[str], fallback: List[str]) -> List[str]:
        merged = []
        for value in (preferred or []) + (fallback or []):
            if value and value not in merged:
                merged.append(value)
        return merged

    def _merge_indicator_values(self, preferred: List[str], fallback: List[str]) -> List[str]:
        merged = self._merge_simple_values(preferred, fallback)
        merged = sorted(merged, key=len, reverse=True)
        filtered: List[str] = []
        for indicator in merged:
            if any(indicator in existing for existing in filtered):
                continue
            filtered.append(indicator)
        return filtered

    def _build_indicator_fields(self, indicators: List[str]) -> List[str]:
        indicator_fields: List[str] = []
        for indicator in indicators or []:
            mapping = self.indicator_mapping.get(indicator)
            if not mapping:
                continue
            field_name, _ = mapping
            if field_name not in indicator_fields:
                indicator_fields.append(field_name)
        return indicator_fields

    def _resolve_intent(self, llm_intent: IntentType, rule_intent: IntentType, slots: SlotResult, question: str) -> IntentType:
        company_count = len(set(slots.companies or []))
        stock_code_count = len(set(slots.stock_codes or []))
        # 同时出现“公司名+股票代码”通常是同一主体，不应被当成多公司对比
        has_real_multi_entity = company_count >= 2 or stock_code_count >= 2
        if any(keyword in question for keyword in self.trend_keywords):
            return IntentType.TREND_ANALYSIS
        if has_real_multi_entity and any(keyword in question for keyword in self.compare_keywords):
            return IntentType.COMPARISON
        if slots.raw_slots.get("value_filter") and not (company_count or stock_code_count):
            return IntentType.RANKING_STAT
        if llm_intent == IntentType.UNKNOWN:
            return rule_intent
        if llm_intent == IntentType.BASIC_QUERY and rule_intent != IntentType.BASIC_QUERY:
            return rule_intent
        return llm_intent

    def _normalize_time_slots(self, slots: SlotResult, question: str) -> SlotResult:
        """修正LLM时间槽位中的过约束，例如“近三年”被误加FY。"""
        tr = getattr(slots, "time_range", None)
        if not tr or not getattr(tr, "periods", None):
            return slots

        q = question or ""
        has_explicit_period = any(
            token in q for token in [
                "年报", "半年报", "中报", "一季报", "二季报", "三季报", "四季报",
                "第一季度", "第二季度", "第三季度", "第四季度", "Q1", "Q2", "Q3", "Q4", "H1", "FY"
            ]
        )
        has_relative_window = any(
            token in q for token in ["近两年", "近三年", "近四年", "近五年", "近几年", "最近几年"]
        )

        if has_relative_window and not has_explicit_period:
            tr.periods = []
            slots.time_range = tr
        return slots

    def _build_rule_fallback(
        self,
        question: str,
        conv_context: ConversationContext,
        is_follow_up: bool
    ) -> tuple[IntentType, SlotResult]:
        intent_result = self.intent_recognizer.recognize(question)
        slots = self.slot_extractor.extract(question)
        intent_type = self._resolve_intent(intent_result.intent_type, intent_result.intent_type, slots, question)
        if is_follow_up and not self._is_industry_wide_question(question):
            slots = self._enrich_slots_from_context(slots, conv_context)
        return intent_type, slots

    def _should_retry_with_rule(self, question: str, slots: SlotResult, data: List[Dict]) -> bool:
        if not self.llm_nl2sql:
            return False
        if not data:
            return True
        if slots.raw_slots.get("value_filter") and not (slots.companies or slots.stock_codes):
            # 阈值筛选类全市场查询允许多条公司记录，不应因重复公司触发回退
            return False
        if len(slots.companies) >= 2:
            found_companies = {row.get("stock_abbr") for row in data if row.get("stock_abbr")}
            if len(found_companies) < len(set(slots.companies)):
                return True
        if any(keyword in question for keyword in self.compare_keywords) and len(data) <= 1 and len(slots.companies) >= 2:
            return True
        return False

    def _recalculate_missing_slots(self, slots: SlotResult, question: str) -> List[str]:
        missing_slots = []
        if not slots.companies and not slots.stock_codes and not self._is_industry_wide_question(question):
            missing_slots.append("company")
        if not slots.indicators:
            missing_slots.append("indicator")
        if not slots.time_range or (
            not slots.time_range.start_year and not slots.time_range.end_year and not slots.time_range.periods
        ):
            missing_slots.append("time")
        return missing_slots

    def _needs_clarification_after_merge(self, slots: SlotResult, question: str) -> bool:
        missing_slots = self._recalculate_missing_slots(slots, question)
        if not missing_slots:
            return False
        if missing_slots == ["company"] and self._is_industry_wide_question(question):
            return False
        if missing_slots == ["time"] and self._can_default_to_latest_period(question, slots):
            return False
        return True

    def _is_industry_wide_question(self, question: str) -> bool:
        """判断是否为全行业问题（不应使用上下文中的公司）"""
        industry_patterns = [
            r'哪些企业', r'哪些公司', r'企业有哪些', r'公司有哪些', r'多少家',
            r'所有公司', r'全部公司', r'66家',
            r'行业', r'中药公司', r'上市公司',
            r'排名前', r'top\s*\d+', r'前\d+',
            r'平均', r'均值', r'总计',
        ]

        for pattern in industry_patterns:
            if re.search(pattern, question, re.IGNORECASE):
                return True
        return False

    def _can_default_to_latest_period(self, question: str, slots: SlotResult) -> bool:
        if self._is_industry_wide_question(question):
            return False
        if not (slots.companies or slots.stock_codes) or not slots.indicators:
            return False

        blockers = [
            "趋势", "变化", "历年", "近年", "近几年", "近三年",
            "排名", "top", "平均", "均值", "总计", "合计",
            "对比", "比较", "同比", "环比"
        ]
        return not any(keyword in question.lower() for keyword in blockers)

    def _convert_llm_result_to_slots(self, llm_result, conv_context: ConversationContext, question: str) -> SlotResult:
        """将LLM结果转换为SlotResult，智能处理上下文"""
        companies = llm_result.companies
        stock_codes = llm_result.stock_codes
        indicators = llm_result.indicators

        # 只有在追问且没有提取到公司时，才使用上下文
        if conv_context.is_follow_up and not companies and not stock_codes:
            if not self._is_industry_wide_question(question):
                if conv_context.current_company:
                    companies = [conv_context.current_company]
                if conv_context.current_stock_code:
                    stock_codes = [conv_context.current_stock_code]

        time_info = llm_result.time_info or {}
        time_range = TimeRange(
            start_year=time_info.get("start_year"),
            end_year=time_info.get("end_year") or time_info.get("year"),
            periods=time_info.get("periods", [])
        )

        # 转换指标名称为字段名
        indicator_fields = []
        for ind in indicators:
            if ind in self.indicator_mapping:
                field_name, _ = self.indicator_mapping[ind]
                indicator_fields.append(field_name)

        missing_slots = []
        if not companies and not stock_codes:
            missing_slots.append("company")
        if not indicators:
            missing_slots.append("indicator")
        if not (time_range.start_year or time_range.end_year or time_range.periods):
            missing_slots.append("time")

        return SlotResult(
            companies=companies,
            stock_codes=stock_codes,
            indicators=indicators,
            indicator_fields=indicator_fields,
            time_range=time_range,
            sort_by=llm_result.sort_info.get("field") if llm_result.sort_info else None,
            sort_order=llm_result.sort_info.get("order") if llm_result.sort_info else None,
            top_n=llm_result.sort_info.get("limit") if llm_result.sort_info else None,
            aggregation=llm_result.aggregation,
            comparison_type=llm_result.comparison_type,
            raw_slots={},
            missing_slots=missing_slots
        )

    def _enrich_slots_from_context(self, slots: SlotResult, context: ConversationContext) -> SlotResult:
        """从上下文补充槽位（仅用于追问）"""
        # 不要为全行业问题补充公司
        if not slots.companies:
            if self._refers_previous_companies((slots.raw_slots or {}).get("question", "")) and context.current_companies:
                slots.companies = context.current_companies[:20]
            elif context.current_company:
                slots.companies = [context.current_company]

        if not slots.stock_codes and context.current_stock_code:
            slots.stock_codes = [context.current_stock_code]

        if not slots.indicators and context.current_indicators:
            slots.indicators = context.current_indicators

        if slots.time_range is None and context.current_year:
            slots.time_range = TimeRange(
                start_year=context.current_year,
                end_year=context.current_year,
                periods=[context.current_period] if context.current_period else []
            )

        return slots

    def _refers_previous_companies(self, question: str) -> bool:
        return any(token in question for token in ["这些公司", "这些企业", "上述公司", "上述企业", "它们", "其中这些"])

    def _execute_sql(self, sql: str, params: Dict) -> List[Dict]:
        """执行SQL查询"""
        if not sql:
            return []

        from sqlalchemy import text

        last_error = None
        for attempt in range(3):
            try:
                with get_db_context() as db:
                    result = db.execute(text(sql), params)
                    columns = result.keys()
                    rows = result.fetchall()
                    normalized_rows = []
                    for row in rows:
                        row_dict = {}
                        for key, value in dict(zip(columns, row)).items():
                            if isinstance(value, Decimal):
                                row_dict[key] = float(value)
                            else:
                                row_dict[key] = value
                        normalized_rows.append(row_dict)
                    return normalized_rows
            except Exception as e:
                last_error = e
                error_code = getattr(getattr(e, "orig", None), "args", [None])[0]
                if error_code == 2003 and attempt < 2:
                    logger.warning(f"数据库连接失败，第{attempt + 1}次重试")
                    time.sleep(0.5)
                    continue
                logger.error(f"SQL执行失败: {e}")
                logger.error(f"SQL: {sql}")
                logger.error(f"Params: {params}")
                raise

        raise last_error

    def _backfill_yoy_if_needed(self, data: List[Dict], slots: SlotResult, question: str) -> List[Dict]:
        """同比字段缺失时按同口径营业收入回算同比，避免空结果。"""
        indicators = set(slots.indicators or [])
        fields = set(slots.indicator_fields or [])
        is_yoy_query = (
            "同比" in (question or "")
            or any("同比" in ind for ind in indicators)
            or "operating_revenue_yoy_growth" in fields
        )
        if not is_yoy_query:
            return data

        target_field = "operating_revenue_yoy_growth"
        needs_backfill = (not data) or all(row.get(target_field) is None for row in data)
        if not needs_backfill:
            return data

        tr = slots.time_range
        if not tr:
            return data

        start_year = tr.start_year
        end_year = tr.end_year
        if not (start_year and end_year and start_year <= end_year):
            return data

        suffix = None
        for p in (tr.periods or []):
            s = str(p).upper()
            for candidate in ["Q1", "Q2", "Q3", "Q4", "H1", "FY"]:
                if candidate in s:
                    suffix = candidate
                    break
            if suffix:
                break
        if not suffix:
            return data

        company = (slots.companies or [None])[0]
        stock_code = (slots.stock_codes or [None])[0]

        sql = """
        SELECT stock_code, stock_abbr, report_year, report_period, total_operating_revenue
        FROM core_performance_indicators_sheet
        WHERE report_year >= :start_year
          AND report_year <= :end_year
          AND report_period LIKE :period_suffix
        """
        params = {
            "start_year": start_year,
            "end_year": end_year,
            "period_suffix": f"%{suffix}",
        }
        if stock_code:
            sql += " AND stock_code = :stock_code"
            params["stock_code"] = stock_code
        elif company:
            sql += " AND stock_abbr = :stock_abbr"
            params["stock_abbr"] = company
        sql += " ORDER BY report_year ASC"

        base_rows = self._execute_sql(sql, params)
        if not base_rows:
            return data

        rebuilt: List[Dict] = []
        prev_revenue = None
        for row in base_rows:
            revenue = row.get("total_operating_revenue")
            yoy = None
            if prev_revenue not in (None, 0) and revenue is not None:
                yoy = (float(revenue) - float(prev_revenue)) / abs(float(prev_revenue)) * 100

            rebuilt.append({
                "stock_code": row.get("stock_code"),
                "stock_abbr": row.get("stock_abbr"),
                "report_year": row.get("report_year"),
                "report_period": row.get("report_period"),
                "operating_revenue_yoy_growth": yoy,
                "total_operating_revenue": revenue,
            })

            if revenue is not None:
                prev_revenue = revenue

        valid = [r for r in rebuilt if r.get("operating_revenue_yoy_growth") is not None]
        return rebuilt if len(valid) >= 1 else data

    def _should_generate_chart(self, question: str, intent_type: IntentType, data: List[Dict]) -> bool:
        """判断是否需要生成图表"""
        if not data or len(data) < 2:
            return False

        chart_keywords = ["图", "趋势", "对比", "比较", "变化", "走势", "可视化", "绘制", "画"]
        if any(kw in question for kw in chart_keywords):
            return True

        if intent_type in [IntentType.TREND_ANALYSIS, IntentType.COMPARISON]:
            return True

        return False

    def _determine_chart_type(self, question: str, intent_type: IntentType) -> ChartType:
        """确定图表类型"""
        question_lower = question.lower()

        if "折线" in question or "趋势" in question or "走势" in question:
            return ChartType.LINE
        if "柱状" in question or "柱形" in question or "条形" in question:
            return ChartType.BAR
        if "饼" in question or "占比" in question or "比例" in question:
            return ChartType.PIE
        if intent_type == IntentType.TREND_ANALYSIS:
            return ChartType.LINE
        if intent_type == IntentType.RANKING_STAT:
            return ChartType.BAR
        if intent_type == IntentType.COMPARISON:
            return ChartType.BAR

        return ChartType.BAR

    def _get_chart_x_field(self, intent_type: IntentType, data: List[Dict]) -> str:
        if intent_type == IntentType.TREND_ANALYSIS:
            if data and "report_year" in data[0]:
                return "report_year"
            return "report_period"
        if data and "stock_abbr" in data[0]:
            return "stock_abbr"
        return "report_period"

    def _get_chart_y_fields(self, slots: SlotResult, data: List[Dict]) -> List[str]:
        if slots.indicator_fields:
            fields = [field for field in slots.indicator_fields if data and field in data[0]]
            if fields:
                return fields[:3]

        if not data:
            return []

        excluded = {"stock_code", "stock_abbr", "report_year", "report_period", "serial_number", "ranking"}
        return [
            key for key, value in data[0].items()
            if key not in excluded and isinstance(value, (int, float))
        ][:3]

    def _get_chart_label_field(self, intent_type: IntentType, data: List[Dict]) -> Optional[str]:
        if not data:
            return None
        if intent_type in [IntentType.COMPARISON, IntentType.RANKING_STAT] and "stock_abbr" in data[0]:
            return "stock_abbr"
        return None

    def _generate_chart_title(self, question: str, slots: SlotResult) -> str:
        """生成图表标题"""
        parts = []

        if slots.companies:
            parts.append("、".join(slots.companies[:3]))

        if slots.indicators:
            parts.append(slots.indicators[0])

        if slots.time_range:
            if slots.time_range.start_year and slots.time_range.end_year:
                if slots.time_range.start_year == slots.time_range.end_year:
                    parts.append(f"{slots.time_range.start_year}年")
                else:
                    parts.append(f"{slots.time_range.start_year}-{slots.time_range.end_year}年")

        if parts:
            return " ".join(parts)

        return question[:30] if len(question) > 30 else question

    def _get_or_create_context(self, session_id: str) -> ConversationContext:
        """获取或创建会话上下文"""
        if session_id not in self.contexts:
            self.contexts[session_id] = ConversationContext(session_id=session_id)
        return self.contexts[session_id]

    def _update_context(self, context: ConversationContext, slots: SlotResult, data: Optional[List[Dict]] = None):
        """更新会话上下文（只在有明确信息时更新）"""
        if slots.companies:
            context.current_company = slots.companies[0]
            context.current_companies = slots.companies[:20]
        if slots.stock_codes:
            context.current_stock_code = slots.stock_codes[0]
        if slots.indicators:
            context.current_indicators = slots.indicators
        if slots.time_range:
            if slots.time_range.end_year:
                context.current_year = slots.time_range.end_year
            if hasattr(slots.time_range, 'periods') and slots.time_range.periods:
                context.current_period = slots.time_range.periods[0] if slots.time_range.periods else None
        if data:
            result_companies = []
            for row in data:
                company = row.get("stock_abbr")
                if company and company not in result_companies:
                    result_companies.append(company)
            if result_companies:
                context.current_companies = result_companies[:20]
                context.current_company = result_companies[0]

    def add_to_history(self, session_id: str, question: str, answer: str):
        conv_context = self._get_or_create_context(session_id)
        conv_context.history.append({
            "question": question,
            "answer": answer,
            "timestamp": datetime.now().isoformat()
        })

    def clear_context(self, session_id: str = "default"):
        if session_id in self.contexts:
            del self.contexts[session_id]

    def get_context(self, session_id: str = "default") -> Optional[ConversationContext]:
        return self.contexts.get(session_id)

    def _build_llm_context(self, conv_context: ConversationContext) -> Dict:
        context = {
            "current_company": conv_context.current_company,
            "current_stock_code": conv_context.current_stock_code,
            "current_year": conv_context.current_year,
            "current_period": conv_context.current_period,
            "current_indicators": conv_context.current_indicators,
            "history": conv_context.history[-3:] if conv_context.history else [],
            "is_follow_up": conv_context.is_follow_up
        }
        return context
