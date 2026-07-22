from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from loguru import logger
import re


@dataclass
class EnhancedInterpretationResult:
    summary: str
    insights: List[str] = field(default_factory=list)
    trends: List[str] = field(default_factory=list)
    comparisons: List[str] = field(default_factory=list)
    anomalies: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    confidence_score: float = 0.9
    reasoning_steps: List[str] = field(default_factory=list)
    key_metrics: Dict[str, Any] = field(default_factory=dict)


class EnhancedResultInterpreter:
    
    def __init__(self):
        self.field_display_names = {
            "total_operating_revenue": "营业收入",
            "net_profit_10k_yuan": "净利润",
            "total_profit": "利润总额",
            "roe": "净资产收益率(ROE)",
            "eps": "每股收益(EPS)",
            "gross_profit_margin": "毛利率",
            "net_profit_margin": "净利率",
            "asset_total_assets": "总资产",
            "operating_cf_net_amount": "经营现金流"
        }
    
    def interpret(self, data: List[Dict], query_type: str, indicators: List[str] = None) -> EnhancedInterpretationResult:
        if not data:
            return EnhancedInterpretationResult(
                summary="未查询到相关数据",
                confidence_score=0.0,
                reasoning_steps=["执行SQL查询", "返回空结果集"]
            )
        
        result = EnhancedInterpretationResult()
        result.reasoning_steps.append(f"Step1: 执行{query_type}类型查询，获取{len(data)}条记录")
        
        if len(data) == 1:
            self._interpret_single_record(result, data[0], indicators)
        elif len(data) > 1:
            if query_type in ["trend_analysis", "aggregation"]:
                self._interpret_trend_data(result, data, indicators)
            elif query_type in ["comparison", "ranking_stat"]:
                self._interpret_comparison_data(result, data, indicators)
            else:
                self._interpret_multi_record(result, data, indicators)
        
        result.confidence_score = self._calculate_confidence(result)
        result.reasoning_steps.append(f"Step{len(result.reasoning_steps)+1}: 生成结论，置信度={result.confidence_score:.0%}")
        
        return result
    
    def _interpret_single_record(self, result: EnhancedInterpretationResult, record: Dict, indicators: List[str]):
        company = record.get("stock_abbr", record.get("公司简称", "公司"))
        period = record.get("report_period", "")
        year = record.get("report_year", "")
        
        metrics = []
        for key in (indicators or ["total_operating_revenue", "net_profit_10k_yuan"]):
            if key in record and record.get(key) is not None:
                value = record[key]
                display_name = self.field_display_names.get(key, key)
                formatted = self._format_value(value, key)
                metrics.append(f"{display_name}: {formatted}")
                result.key_metrics[key] = value
        
        period_display = f"{year}年" if year else period
        result.summary = f"{company}{period_display}{'，'.join(metrics[:3])}"
        result.insights.append(f"该期间{company}财务数据完整")
        
        result.reasoning_steps.append(f"Step2: 解析单条记录 - {company}({period_display})")
    
    def _interpret_trend_data(self, result: EnhancedInterpretationResult, data: List[Dict], indicators: List[str]):
        if len(data) < 2:
            self._interpret_multi_record(result, data, indicators)
            return
        
        indicator = indicators[0] if indicators else "total_operating_revenue"
        display_name = self.field_display_names.get(indicator, indicator)
        
        first_val = data[0].get(indicator)
        last_val = data[-1].get(indicator)
        
        if first_val and last_val and isinstance(first_val, (int, float)) and isinstance(last_val, (int, float)):
            if first_val != 0:
                total_change = ((last_val - first_val) / abs(first_val)) * 100
                change_direction = "增长" if total_change > 0 else "下降"
                
                result.trends.append(f"{display_name}整体{change_direction}{abs(total_change):.1f}%")
                result.summary = f"从{data[0].get('report_year')}到{data[-1].get('report_year')},{display_name}{change_direction}{abs(total_change):.1f}%"
            
            for i in range(1, len(data)):
                prev = data[i-1].get(indicator)
                curr = data[i].get(indicator)
                if prev and curr and isinstance(prev, (int, float)) and isinstance(curr, (int, float)) and prev != 0:
                    qoq = ((curr - prev) / abs(prev)) * 100
                    period_curr = data[i].get("report_period", f"第{i+1}期")
                    if abs(qoq) > 30:
                        result.anomalies.append(f"{period_curr}环比变化{qoq:.1f}%，可能存在拐点或异常")
                    elif abs(qoq) > 15:
                        result.recommendations.append(f"关注{period_curr}的较大波动（{qoq:+.1f}%）")
        
        result.reasoning_steps.append(f"Step2: 分析时间序列趋势（{len(data)}个数据点）")
        result.reasoning_steps.append("Step3: 计算同比/环比增长率并识别异常值")
    
    def _interpret_comparison_data(self, result: EnhancedInterpretationResult, data: List[Dict], indicators: List[str]):
        if len(data) < 2:
            return
        
        indicator = indicators[0] if indicators else "total_operating_revenue"
        display_name = self.field_display_names.get(indicator, indicator)
        
        sorted_data = sorted(data, key=lambda x: x.get(indicator, 0) or 0, reverse=True)
        
        top_items = []
        for i, record in enumerate(sorted_data[:5]):
            company = record.get("stock_abbr", "未知")
            val = record.get(indicator)
            formatted = self._format_value(val, indicator) if val else "-"
            top_items.append(f"{i+1}. {company}: {formatted}")
        
        result.summary = f"{display_name}排名：{'；'.join(top_items[:3])}"
        result.comparisons.extend(top_items)
        
        if len(sorted_data) >= 2:
            max_val = sorted_data[0].get(indicator)
            min_val = sorted_data[-1].get(indicator)
            max_company = sorted_data[0].get("stock_abbr", "")
            min_company = sorted_data[-1].get("stock_abbr", "")
            
            if max_val and min_val and isinstance(max_val, (int, float)) and isinstance(min_val, (int, float)) and min_val != 0:
                diff_ratio = ((max_val - min_val) / abs(min_val)) * 100
                result.comparisons.append(f"{max_company}是{min_company}的{diff_ratio:.1f}倍")
                result.anomalies.append(f"最大最小差距显著（{diff_ratio:.0f}倍），建议关注原因")
        
        result.reasoning_steps.append(f"Step2: 对比分析{len(data)}个实体数据")
        result.reasoning_steps.append("Step3: 排序识别TopN和异常差异")
    
    def _interpret_multi_record(self, result: EnhancedInterpretationResult, data: List[Dict], indicators: List[str]):
        companies = list(set([r.get("stock_abbr", r.get("公司简称", "")) for r in data if r.get("stock_abbr") or r.get("公司简称")]))
        periods = list(set([r.get("report_period", "") for r in data if r.get("report_period")]))
        
        result.summary = f"共查询到{len(data)}条记录，涉及{'、'.join(companies[:5])}等{len(companies)}家公司"
        
        if len(companies) == 1 and len(periods) > 1:
            indicator = indicators[0] if indicators else "total_operating_revenue"
            first = data[0].get(indicator)
            last = data[-1].get(indicator)
            if first and last and isinstance(first, (int, float)) and isinstance(last, (int, float)) and first != 0:
                change = ((last - first) / abs(first)) * 100
                result.trends.append(f"从{periods[0]}到{periods[-1]}变化{change:+.1f}%")
        
        result.reasoning_steps.append(f"Step2: 汇总{len(data)}条多维度数据")
    
    def _format_value(self, value, field_name=None) -> str:
        if value is None:
            return "-"
        
        if isinstance(value, (int, float)):
            if abs(value) >= 100000000:
                return f"{value/100000000:.2f}亿元"
            elif abs(value) >= 10000:
                return f"{value/10000:.2f}万元"
            elif any(k in (field_name or "") for k in ["roe", "margin", "率"]):
                return f"{value:.2f}%"
            else:
                return f"{value:.2f}"
        
        return str(value)
    
    def _calculate_confidence(self, result: EnhancedInterpretationResult) -> float:
        confidence = 0.7
        
        if result.summary and len(result.summary) > 10:
            confidence += 0.1
        
        if result.trends or result.comparisons:
            confidence += 0.05
        
        if result.key_metrics:
            confidence += 0.05
        
        if result.anomalies:
            confidence -= 0.1
            confidence = max(confidence, 0.5)
        
        if result.reasoning_steps:
            confidence += 0.05
        
        return min(max(confidence, 0.0), 1.0)
