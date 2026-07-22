from dataclasses import dataclass, field
from typing import List, Dict, Optional
from loguru import logger


@dataclass
class InterpretationResult:
    summary: str
    insights: List[str] = field(default_factory=list)
    trends: List[str] = field(default_factory=list)
    comparisons: List[str] = field(default_factory=list)
    anomalies: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)


class ResultInterpreter:
    def __init__(self):
        self.field_labels = {
            "total_operating_revenue": "营业总收入",
            "operating_revenue_yoy_growth": "营业总收入同比增长率",
            "net_profit_10k_yuan": "净利润",
            "net_profit": "净利润",
            "net_profit_yoy_growth": "净利润同比增长率",
            "total_profit": "利润总额",
            "asset_total_assets": "资产总额",
            "liability_total_liabilities": "负债总额",
            "equity_total_owners_equity": "股东权益总额",
            "operating_cf_net_amount": "经营性现金流量净额",
            "core_value": "核心业绩指标表数值",
            "income_value": "利润表数值",
            "value_diff": "差值",
            "calculated_value": "指标值",
            "agg_value": "聚合值",
            "company_count": "公司数量",
        }
        self.indicator_preferred_fields = {
            "营业总收入同比增长率": ["operating_revenue_yoy_growth"],
            "营业收入同比增长率": ["operating_revenue_yoy_growth"],
            "营收同比增长率": ["operating_revenue_yoy_growth"],
            "净利润同比增长率": ["net_profit_yoy_growth"],
        }

    def _get_numeric_fields(self, row: Dict) -> List[str]:
        excluded = {"stock_code", "stock_abbr", "report_year", "report_period", "serial_number", "ranking", "rn"}
        fields = []
        for key, value in row.items():
            if key in excluded or value is None:
                continue
            if isinstance(value, (int, float)):
                fields.append(key)
        return fields

    def _get_field_label(self, field_name: str) -> str:
        return self.field_labels.get(field_name, field_name)

    def _format_indicator_value(self, value, indicator_name: str, field_name: Optional[str] = None) -> str:
        if value is None:
            return "-"
        percent_fields = {"roe", "operating_revenue_yoy_growth", "net_profit_yoy_growth", "net_profit_qoq_growth"}
        if field_name in percent_fields or (field_name == "calculated_value" and "率" in indicator_name):
            return f"{float(value):.2f}%"
        return self._format_metric_value(value, field_name)

    def _format_metric_value(self, value, field_name: Optional[str] = None) -> str:
        if value is None:
            return "-"
        numeric_value = float(value)
        if field_name == "roe":
            return f"{numeric_value:.2f}%"
        if abs(numeric_value) >= 100000:
            return f"{numeric_value / 10000:.2f}亿元"
        return f"{numeric_value:.2f}万元"
    
    def interpret(
        self,
        data: List[Dict],
        query_type: str,
        indicators: List[str] = None,
        question: str = ""
    ) -> InterpretationResult:
        if not data:
            return InterpretationResult(
                summary="当前库中未检索到满足条件的记录。",
                insights=[],
                trends=[],
                comparisons=[],
                anomalies=[],
                recommendations=[]
            )
        
        indicator_name = indicators[0] if indicators else "财务指标"
        
        if query_type == "trend_analysis":
            return self._interpret_trend(data, indicator_name)
        elif query_type == "ranking_stat":
            return self._interpret_ranking(data, indicator_name, question)
        elif query_type == "comparison":
            return self._interpret_comparison(data, indicator_name, question)
        elif query_type == "aggregation":
            return self._interpret_aggregation(data, indicator_name)
        else:
            return self._interpret_basic(data, indicator_name)
    
    def _interpret_basic(self, data: List[Dict], indicator_name: str) -> InterpretationResult:
        insights = []
        
        if len(data) == 1:
            row = data[0]
            company = row.get("stock_abbr", "公司")
            period = row.get("report_period", "")

            numeric_fields = self._get_numeric_fields(row)
            if numeric_fields:
                if len(numeric_fields) == 1:
                    value_key = numeric_fields[0]
                    value = row.get(value_key)
                    if value_key == "roe":
                        summary = f"截至{period}，{company}的{indicator_name}为{float(value):.2f}%。"
                    elif value_key == "calculated_value" and "率" in indicator_name:
                        summary = f"截至{period}，{company}的{indicator_name}为{float(value):.2f}%。"
                    else:
                        summary = f"截至{period}，{company}的{indicator_name}为{self._format_metric_value(value, value_key)}。"
                else:
                    parts = [
                        f"{self._get_field_label(key)}={self._format_indicator_value(row.get(key), indicator_name, key)}"
                        for key in numeric_fields[:3]
                    ]
                    summary = f"截至{period}，{company}的{indicator_name}结果为：" + "，".join(parts) + "。"
            else:
                summary = f"截至{period}，{company}的{indicator_name}数据暂缺。"
        else:
            companies = list({row.get("stock_abbr", "") for row in data if row.get("stock_abbr")})
            company = data[0].get("stock_abbr", "公司") if data else "公司"
            
            for i, row in enumerate(data[:10]):
                period = row.get("report_period", "")
                numeric_fields = self._get_numeric_fields(row)
                if not numeric_fields:
                    continue

                prefix = f"{row.get('stock_abbr')} " if len(companies) > 1 else ""
                if row.get("stock_code"):
                    prefix = f"{prefix}({row.get('stock_code')}) ".replace("  ", " ")

                values_text = "，".join(
                    f"{self._get_field_label(field)}={self._format_indicator_value(row.get(field), indicator_name, field)}"
                    for field in numeric_fields[:3]
                )
                insights.append(f"• {prefix}{period}: {values_text}".strip())
            
            if len(data) > 10:
                insights.append(f"• ... 还有{len(data) - 10}条记录")
            
            if len(companies) > 1:
                summary = f"查询到{len(data)}条{indicator_name}相关记录，涉及{len(companies)}家公司："
            else:
                summary = f"查询到{company}的{len(data)}条{indicator_name}相关记录："
        
        return InterpretationResult(
            summary=summary,
            insights=insights if len(data) > 1 else [],
            trends=[],
            comparisons=[],
            anomalies=[],
            recommendations=[]
        )
    
    def _interpret_trend(self, data: List[Dict], indicator_name: str) -> InterpretationResult:
        if not data:
            return InterpretationResult(summary="无趋势数据")
        
        company = data[0].get("stock_abbr", "公司") if data else "公司"
        summary = f"{company}的{indicator_name}趋势分析，共{len(data)}个时间点。"
        
        insights = []
        trends = []
        if len(data) >= 2:
            first_year = data[0].get('report_year', '')
            last_year = data[-1].get('report_year', '')
            trends.append(f"数据覆盖{first_year}年至{last_year}年")

            numeric_field = None
            preferred = self.indicator_preferred_fields.get(indicator_name, [])
            for field in preferred:
                if field in data[0]:
                    numeric_field = field
                    break

            if not numeric_field:
                for key in data[0].keys():
                    if key in ["stock_abbr", "stock_code", "report_year", "report_period"]:
                        continue
                    has_numeric = any(isinstance(row.get(key), (int, float)) for row in data)
                    if has_numeric:
                        numeric_field = key
                        break

            if numeric_field:
                valid_values = [row.get(numeric_field) for row in data if isinstance(row.get(numeric_field), (int, float))]
                start_value = valid_values[0] if valid_values else None
                end_value = valid_values[-1] if valid_values else None
                if isinstance(start_value, (int, float)) and isinstance(end_value, (int, float)) and start_value != 0:
                    percent_fields = {"roe", "operating_revenue_yoy_growth", "net_profit_yoy_growth", "net_profit_qoq_growth"}
                    if numeric_field in percent_fields:
                        delta_pp = end_value - start_value
                        direction = "上升" if delta_pp >= 0 else "下降"
                        trends.append(f"{indicator_name}整体{direction}{abs(delta_pp):.2f}个百分点。")
                    else:
                        delta = ((end_value - start_value) / abs(start_value)) * 100
                        direction = "增长" if delta >= 0 else "下降"
                        trends.append(f"{indicator_name}整体{direction}{abs(delta):.2f}%。")
                for row in data[:10]:
                    period = row.get("report_period") or row.get("report_year")
                    value = row.get(numeric_field)
                    insights.append(f"• {period}: {self._format_indicator_value(value, indicator_name, numeric_field)}")
        
        return InterpretationResult(
            summary=summary,
            insights=insights,
            trends=trends,
            comparisons=[],
            anomalies=[],
            recommendations=[]
        )
    
    def _interpret_ranking(self, data: List[Dict], indicator_name: str, question: str = "") -> InterpretationResult:
        threshold_style = any(keyword in question for keyword in ["超过", "高于", "低于", "不少于", "不低于", "至少"])
        if threshold_style:
            summary = f"满足条件的公司共{len(data)}家。"
        else:
            summary = f"{indicator_name}排名统计，共{len(data)}家公司。"
        
        insights = []
        numeric_field = None
        if data:
            for key, value in data[0].items():
                if key not in ["stock_code", "stock_abbr", "report_year", "report_period", "ranking"] and isinstance(value, (int, float)):
                    numeric_field = key
                    break

        for index, row in enumerate(data[:10], start=1):
            company = row.get("stock_abbr", "")
            if not company:
                continue
            stock_code = row.get("stock_code")
            value_text = ""
            if numeric_field and row.get(numeric_field) is not None:
                value_text = f"（{self._format_indicator_value(row.get(numeric_field), indicator_name, numeric_field)}）"
            company_text = f"{company}（{stock_code}）" if stock_code else company
            if threshold_style:
                insights.append(f"{company_text}{value_text}")
            else:
                insights.append(f"第{index}名：{company_text}{value_text}")

        return InterpretationResult(
            summary=summary,
            insights=insights,
            trends=[],
            comparisons=[],
            anomalies=[],
            recommendations=[]
        )

    def _interpret_aggregation(self, data: List[Dict], indicator_name: str) -> InterpretationResult:
        row = data[0] if data else {}
        value = row.get("agg_value")
        company_count = row.get("company_count")

        if value is None:
            return InterpretationResult(summary=f"{indicator_name}聚合结果暂无。")

        if "率" in indicator_name:
            summary = f"{indicator_name}聚合结果为{float(value):.2f}%。"
        else:
            summary = f"{indicator_name}聚合结果为{self._format_metric_value(value)}。"
        insights = []
        if company_count:
            insights.append(f"统计样本公司数为{int(company_count)}家")

        return InterpretationResult(
            summary=summary,
            insights=insights,
            trends=[],
            comparisons=[],
            anomalies=[],
            recommendations=[]
        )
    
    def _interpret_comparison(self, data: List[Dict], indicator_name: str, question: str = "") -> InterpretationResult:
        companies = list(set([d.get("stock_abbr", "") for d in data if d.get("stock_abbr")]))
        summary = f"{indicator_name}对比分析，涉及{len(companies)}家公司。"
        
        comparisons = []
        numeric_field = None
        if data:
            for key, value in data[0].items():
                if key not in ["stock_code", "stock_abbr", "report_year", "report_period", "ranking"] and isinstance(value, (int, float)):
                    numeric_field = key
                    break

        if len(companies) >= 2 and numeric_field:
            sorted_rows = sorted(
                [row for row in data if row.get(numeric_field) is not None],
                key=lambda row: row.get(numeric_field, 0),
                reverse=True
            )
            if sorted_rows:
                winner = sorted_rows[0]
                if any(keyword in question for keyword in ["最高", "更高", "最大", "最好", "优于"]):
                    summary = (
                        f"{winner.get('stock_abbr', '该公司')}的{indicator_name}更高，"
                        f"为{self._format_indicator_value(winner.get(numeric_field), indicator_name, numeric_field)}。"
                    )

            for row in sorted_rows[:10]:
                comparisons.append(
                    f"{row.get('stock_abbr', '公司')} {row.get('report_period', '')}: "
                    f"{self._format_indicator_value(row.get(numeric_field), indicator_name, numeric_field)}"
                )
        elif len(companies) >= 2:
            comparisons.append(f"对比公司: {', '.join(companies[:5])}")

        return InterpretationResult(
            summary=summary,
            insights=[],
            trends=[],
            comparisons=comparisons,
            anomalies=[],
            recommendations=[]
        )
