from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import re
import os
import json
import requests
from loguru import logger


@dataclass
class ScientificAnswer:
    summary: str
    key_findings: List[str]
    evidence: List[Dict[str, Any]]
    methodology: str
    confidence: float
    limitations: List[str]
    recommendations: List[str]
    data_table: str = ""
    sql_query: str = ""
    analysis_dimensions: List[Dict] = None


class ScientificAnswerGenerator:
    def __init__(self):
        self.answer_templates = {
            "financial_query": self._generate_financial_answer,
            "research_query": self._generate_research_answer,
            "hybrid_query": self._generate_hybrid_answer,
        }
    
    def generate(
        self,
        query: str,
        intent: str,
        data: List[Dict] = None,
        rag_result: Dict = None,
        sql: str = None
    ) -> ScientificAnswer:
        if intent == "financial_report":
            return self._generate_financial_answer(query, data, sql)
        elif intent == "research_report":
            return self._generate_research_answer(query, rag_result)
        else:
            return self._generate_hybrid_answer(query, data, rag_result, sql)
    
    def _generate_financial_answer(
        self,
        query: str,
        data: List[Dict],
        sql: str
    ) -> ScientificAnswer:
        if not data:
            return ScientificAnswer(
                summary="未找到相关财务数据。",
                key_findings=[],
                evidence=[],
                methodology="数据库查询",
                confidence=0.0,
                limitations=["数据库中无匹配记录"],
                recommendations=["请核实查询条件是否正确"],
                data_table="",
                sql_query=sql or "",
                analysis_dimensions=[]
            )
        
        summary = self._summarize_financial_data(data, query)
        key_findings = self._extract_key_findings(data)
        evidence = self._build_evidence_chain(data, sql)
        methodology = self._describe_methodology(sql)
        confidence = self._calculate_confidence(data)
        limitations = self._identify_limitations(data, query)
        recommendations = self._generate_recommendations(data, query)
        data_table = self._build_data_table(data)
        analysis_dimensions = self._build_analysis_dimensions(data, query)
        
        return ScientificAnswer(
            summary=summary,
            key_findings=key_findings,
            evidence=evidence,
            methodology=methodology,
            confidence=confidence,
            limitations=limitations,
            recommendations=recommendations,
            data_table=data_table,
            sql_query=sql or "",
            analysis_dimensions=analysis_dimensions
        )
    
    def _generate_research_answer(
        self,
        query: str,
        rag_result: Dict
    ) -> ScientificAnswer:
        if not rag_result or not rag_result.get("sources"):
            return ScientificAnswer(
                summary="未找到相关研报信息。",
                key_findings=[],
                evidence=[],
                methodology="研报知识库检索",
                confidence=0.0,
                limitations=["知识库中无匹配内容"],
                recommendations=["请尝试其他关键词"],
                data_table="",
                sql_query="",
                analysis_dimensions=[]
            )
        
        sources = rag_result.get("sources", [])
        rag_answer = rag_result.get("answer", "")
        
        logger.debug(f"_generate_research_answer: query={query[:50]}, sources={len(sources)}")
        
        query_keywords = self._extract_query_keywords(query)
        negative_kws = self._get_negative_keywords(query)

        logger.debug(f"Keywords: positive={query_keywords}, negative={negative_kws}")
        
        scored_sources = []
        for idx, src in enumerate(sources[:15]):
            highlight = src.get("highlight", "") or ""
            source_name = src.get("source", "") or ""
            combined_text = (source_name + " " + highlight).lower()
            
            pos_score = sum(1 for kw in query_keywords if kw in combined_text)
            neg_score = sum(1 for kw in negative_kws if kw in combined_text)
            
            net_score = pos_score - (neg_score * 3)
            
            src["_pos_relevance"] = pos_score
            src["_neg_relevance"] = neg_score
            src["_net_score"] = net_score
            
            short_name = source_name.split("/")[-1] if "/" in source_name else source_name[:50]
            logger.debug(f"Source[{idx}]: {short_name}, pos={pos_score}, neg={neg_score}, net={net_score}")
            
            if net_score >= 0 or pos_score >= 2:
                scored_sources.append(src)
        
        scored_sources.sort(key=lambda x: x.get("_net_score", 0), reverse=True)
        
        good_sources = [s for s in scored_sources if s.get("_net_score", 0) > 0]
        ok_sources = [s for s in scored_sources if s.get("_pos_relevance", 0) >= 2]
        
        if good_sources:
            filtered_sources = good_sources[:5]
            logger.debug(f"Selected {len(good_sources)} good sources (net>0)")
        elif ok_sources:
            filtered_sources = ok_sources[:5]
            logger.debug(f"Selected {len(ok_sources)} ok sources (pos>=2)")
        elif scored_sources:
            best = scored_sources[0]
            filtered_sources = [best]
            logger.debug(f"Fallback to best single source")
        else:
            filtered_sources = sources[:3]
            logger.debug(f"No match, using original top3")

        logger.debug(f"Final selected {len(filtered_sources)} sources")
        
        source_texts = []
        for i, src in enumerate(filtered_sources[:5], 1):
            highlight = src.get("highlight", "")
            source_name = src.get("source", "").split("/")[-1] if "/" in src.get("source", "") else src.get("source", "")
            source_texts.append(f"[来源{i}] {source_name}:\n{highlight[:500]}")
        
        context = "\n\n".join(source_texts)
        
        llm_answer = self._llm_synthesize_research(query, context, rag_answer)
        
        parsed = self._parse_structured_response(llm_answer, filtered_sources)
        
        return ScientificAnswer(
            summary=parsed.get("summary", llm_answer[:800] if llm_answer else "未找到相关研报内容。"),
            key_findings=parsed.get("key_findings", []),
            evidence=parsed.get("evidence", []),
            methodology="基于研报知识库的语义检索与LLM智能整合",
            confidence=self._calculate_rag_confidence(sources),
            limitations=parsed.get("limitations", ["以上信息仅供参考，不构成投资建议"]),
            recommendations=parsed.get("recommendations", []),
            data_table=parsed.get("data_table", ""),
            sql_query="",
            analysis_dimensions=parsed.get("analysis_dimensions", [])
        )
    
    def _extract_query_keywords(self, query: str) -> List[str]:
        keywords = []
        keyword_map = {
            "中药": ["中药", "中成药", "中医药", "药材", "饮片", "配方颗粒"],
            "医保": ["医保", "医保目录", "国家医保", "纳入医保", "医保谈判"],
            "新增": ["新增", "新进", "首次纳入", "新纳入", "新入选"],
            "产品": ["产品", "品种", "药品", "药物", "制剂"],
            "企业": ["企业", "公司", "药业", "医药", "生物"],
            "行业": ["行业", "市场", "赛道", "格局", "趋势"],
            "政策": ["政策", "集采", "带量采购", "监管", "审批"],
            "财务": ["营收", "利润", "收入", "ROE", "净利润", "增长率"],
        }
        
        query_lower = query.lower()
        for category, kws in keyword_map.items():
            for kw in kws:
                if kw in query:
                    keywords.append(kw.lower())
                    break
        
        extra_words = re.findall(r'[\u4e00-\u9fff]{2,4}', query)
        for w in extra_words:
            if w.lower() not in keywords and len(w) >= 2:
                keywords.append(w.lower())
        
        return list(set(keywords))
    
    def _get_negative_keywords(self, query: str) -> List[str]:
        negative_kws = []
        
        query_lower = query.lower()
        
        if any(kw in query_lower for kw in ["中药", "中成药", "中医药", "药材"]):
            negative_kws.extend([
                "眼科", "滴眼", "眼用", "白内障", "青光眼", "视疲劳",
                "诊断剂", "造影剂", "眼科用药", "人工泪液",
                "角膜", "视网膜", "晶状体", "近视", "远视",
                "西药", "化学药", "生物制剂", "疫苗"
            ])
        
        if any(kw in query_lower for kw in ["医保", "医保目录", "纳入医保"]):
            negative_kws.extend([
                "临床试验", "研发管线", "在研项目", "IND", "NDA",
                "技术平台", "专利布局", "学术会议", "基础研究"
            ])
        
        if any(kw in query_lower for kw in ["新增", "新进", "首次纳入", "新入选"]):
            negative_kws.extend([
                "调出", "剔除", "取消", "降价", "集采中标",
                "存量品种", "续约", "协议期"
            ])
        
        if any(kw in query_lower for kw in ["企业", "公司", "药业"]):
            negative_kws.extend([
                "医院", "诊所", "药店", "流通商", "经销商",
                "CRO", "CDMO", "外包服务"
            ])
        
        if any(kw in query_lower for kw in ["财务", "营收", "利润", "收入"]):
            negative_kws.extend([
                "临床数据", "疗效评价", "不良反应", "副作用",
                "药理机制", "分子结构", "合成路线"
            ])
        
        return list(set(negative_kws))
    
    def _llm_synthesize_research(self, query: str, context: str, rag_answer: str) -> str:
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        model = os.getenv("DEEPSEEK_REASONER_MODEL", "deepseek-reasoner")
        
        logger.debug(f"LLM synthesis: model={model}, key={'set' if api_key else 'missing'}")
        
        if not api_key:
            logger.warning("No API key for research synthesis, using fallback")
            return rag_answer or "未找到相关研报内容。"
        
        ref_summary = f"\n【参考摘要】\n{rag_answer[:600]}" if rag_answer else ""

        prompt = f"""你是一位专业的中医药行业分析师。请根据以下研报资料，对用户问题进行深度分析和回答。

【用户问题】
{query}

【参考资料】
{context}
{ref_summary}

【重要规则 - 必须严格遵守】
1. **相关性优先**：只分析与用户问题直接相关的内容。如果资料讨论的是其他主题（如眼科用药、滴眼液、西药等与中药/医保目录无关的内容），必须忽略这些内容。
2. **不编造数据**：如果资料中没有直接相关的信息，请明确说明"根据现有资料未找到具体信息"，不要用无关数据凑数。
3. **聚焦主题**：本问题的核心主题是"{query}"，所有分析都必须围绕这个主题展开。

请按以下结构输出（使用Markdown格式）：

## 1.核心结论
用2-3句话概括核心发现。如果有具体数据（药品名称、企业、数量、金额等），请以表格形式列出。
如果资料中确实没有相关信息，请写："根据提供的研报资料，暂未找到关于'{query}'的具体数据。"

## 2.逻辑分析
从以下维度展开分析：
- 整体情况/背景
- 关键数据/趋势
- 政策影响或市场影响

## 3.行业影响
分析该事件对行业的影响，包括：
- 短期影响
- 长期趋势
- 相关受益/受损方

## 4.重点关注
列出最相关的企业及其受益逻辑（如有）"""

        try:
            response = requests.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "你是一位专业的中医药行业分析师，擅长从研报中提取关键信息并进行结构化分析。回答要专业、准确、有数据支撑。"},
                        {"role": "user", "content": prompt}
                    ],
                    "max_tokens": 2000,
                    "temperature": 0.3
                },
                timeout=60
            )
            
            if response.status_code == 200:
                result = response.json()
                answer_text = result["choices"][0]["message"]["content"]
                logger.info(f"LLM synthesis completed: {len(answer_text)} chars")
                return answer_text
            else:
                logger.warning(f"LLM API error: {response.status_code}")
                return rag_answer or "研报信息整理失败。"
                
        except Exception as e:
            logger.error(f"LLM synthesis failed: {e}")
            return rag_answer or "研报信息整理失败。"
    
    def _parse_structured_response(self, text: str, sources: List[Dict]) -> Dict:
        findings = []
        evidence = []
        limitations = []
        recommendations = []
        data_table = ""
        analysis_dimensions = []
        
        lines = text.split("\n")
        current_section = None
        
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            
            lower_stripped = stripped.lower()
            
            if "核心结论" in stripped or "1." in stripped and "结论" in lower_stripped:
                current_section = "summary"
                continue
            elif "逻辑分析" in stripped or "2." in stripped and ("分析" in lower_stripped or "情况" in lower_stripped):
                current_section = "analysis"
                continue
            elif "行业影响" in stripped or "3." in stripped and "影响" in lower_stripped:
                current_section = "impact"
                continue
            elif "重点关注" in stripped or "4." in stripped and ("关注" in lower_stripped or "企业" in lower_stripped):
                current_section = "companies"
                continue
            
            if stripped.startswith("- ") or stripped.startswith("* ") or stripped.startswith("• "):
                content = stripped[2:].strip()
                if len(content) > 10:
                    findings.append(content)
            
            if current_section == "companies" and ("：" in stripped or ":" in stripped):
                parts = re.split(r'[：:]', stripped, 1)
                if len(parts) == 2:
                    analysis_dimensions.append({
                        "title": parts[0].strip().lstrip("-*• "),
                        "items": [{"name": parts[1].strip()[:50]}]
                    })
        
        if "|" in text and ("序号" in text or "企业" in text or "药品" in text):
            table_match = re.search(r'(\|.+\|[\s\S]*?\|(?:\||$))', text)
            if table_match:
                nl = "\n"
                data_table = f"<table>{table_match.group(1).replace('|', '<td>').replace(nl, '</tr><tr>')}</table>"
        
        for i, src in enumerate(sources[:5], 1):
            highlight = (src.get("highlight") or "")[:200]
            source_path = src.get("source", "")
            source_name = source_path.split("/")[-1] if "/" in source_path else source_path
            evidence.append({
                "type": "research_report",
                "description": f"参考文献{i}: {source_name}",
                "content": highlight,
                "source": source_name,
                "reliability": "中高"
            })
        
        if not limitations:
            limitations = [
                "研报观点反映的是分析师当时的判断，请注意时效性",
                "以上信息仅供参考，不构成任何投资建议"
            ]
        
        if not recommendations:
            recommendations = ["建议阅读原始研报全文以获取完整的分析逻辑和数据支撑"]
        
        return {
            "key_findings": findings[:8],
            "evidence": evidence,
            "limitations": limitations,
            "recommendations": recommendations,
            "data_table": data_table,
            "analysis_dimensions": analysis_dimensions
        }
    
    def _generate_hybrid_answer(
        self,
        query: str,
        data: List[Dict],
        rag_result: Dict,
        sql: str
    ) -> ScientificAnswer:
        financial_answer = self._generate_financial_answer(query, data, sql) if data else None
        research_answer = self._generate_research_answer(query, rag_result) if rag_result else None
        
        summary_parts = []
        if financial_answer:
            summary_parts.append(financial_answer.summary)
        if research_answer:
            if summary_parts:
                summary_parts.append(f"\n\n【研报参考】{research_answer.summary}")
            else:
                summary_parts.append(research_answer.summary)
        
        summary = "\n".join(summary_parts) if summary_parts else "未找到相关信息。"
        
        key_findings = []
        if financial_answer:
            key_findings.extend(financial_answer.key_findings)
        if research_answer:
            key_findings.extend(research_answer.key_findings)
        
        evidence = []
        if financial_answer:
            evidence.extend(financial_answer.evidence)
        if research_answer:
            evidence.extend(research_answer.evidence)
        
        methodology = "多源数据融合分析：数据库查询 + 研报知识库检索"
        
        confidence = 0.0
        if financial_answer and research_answer:
            confidence = (financial_answer.confidence + research_answer.confidence) / 2
        elif financial_answer:
            confidence = financial_answer.confidence
        elif research_answer:
            confidence = research_answer.confidence
        
        limitations = []
        if financial_answer:
            limitations.extend(financial_answer.limitations)
        if research_answer:
            limitations.extend(research_answer.limitations)
        
        recommendations = []
        if financial_answer:
            recommendations.extend(financial_answer.recommendations)
        if research_answer:
            recommendations.extend(research_answer.recommendations)
        
        data_table = financial_answer.data_table if financial_answer else ""
        sql_query = financial_answer.sql_query if financial_answer else ""
        analysis_dimensions = financial_answer.analysis_dimensions if financial_answer else []
        
        return ScientificAnswer(
            summary=summary,
            key_findings=key_findings,
            evidence=evidence,
            methodology=methodology,
            confidence=confidence,
            limitations=limitations,
            recommendations=recommendations,
            data_table=data_table,
            sql_query=sql_query,
            analysis_dimensions=analysis_dimensions
        )
    
    def _summarize_financial_data(self, data: List[Dict], query: str) -> str:
        if not data:
            return "未找到相关财务数据。"
        
        field_name_mapping = {
            "total_operating_revenue": "营业收入",
            "net_profit_10k_yuan": "净利润",
            "total_profit": "利润总额",
            "asset_total_assets": "总资产",
            "equity_total_owners_equity": "净资产",
            "eps": "每股收益",
            "roe": "净资产收益率",
            "gross_profit_margin": "毛利率",
            "net_profit_margin": "净利率",
            "operating_cf_net_amount": "经营现金流",
            "net_asset_per_share": "每股净资产",
            "net_profit_excl_non_recurring": "扣非净利润",
            "operating_cf_per_share": "每股经营现金流"
        }
        
        def format_value(value, field_name):
            if value is None or value == "":
                return None
            
            display_name = field_name_mapping.get(field_name, field_name)
            
            if isinstance(value, (int, float)):
                if abs(value) >= 100000000:
                    return f"{display_name}{value/100000000:.2f}亿元"
                elif abs(value) >= 10000:
                    return f"{display_name}{value/10000:.2f}万元"
                elif abs(value) >= 1:
                    return f"{display_name}{value:.2f}元"
                else:
                    unit = "%" if any(k in display_name for k in ["率", "ROE", "EPS"]) else ""
                    return f"{display_name}{value:.2f}{unit}"
            
            return f"{display_name}{value}"
        
        def format_period(period_str):
            period_upper = str(period_str).upper()
            year_match = re.match(r'(\d{4})', str(period_str))
            year = year_match.group(1) if year_match else ""
            
            if 'FY' in period_upper:
                return f"{year}年年报"
            elif 'H1' in period_upper:
                return f"{year}年半年报"
            elif 'Q1' in period_upper:
                return f"{year}年一季报"
            elif 'Q2' in period_upper:
                return f"{year}年二季报"
            elif 'Q3' in period_upper:
                return f"{year}年三季报"
            elif 'Q4' in period_upper:
                return f"{year}年四季报"
            else:
                return period_str
        
        companies = list(set([row.get("stock_abbr", row.get("公司简称", row.get("公司名称", ""))) for row in data if row.get("stock_abbr") or row.get("公司简称")]))
        periods = list(set([row.get("report_period", row.get("report_year", "")) for row in data if row.get("report_period") or row.get("report_year")]))
        
        if len(companies) == 1 and len(data) == 1:
            company = companies[0]
            raw_period = periods[0]
            period = format_period(raw_period)
            
            metrics = []
            for key, value in data[0].items():
                if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                    formatted = format_value(value, key)
                    if formatted:
                        metrics.append(formatted)
            
            if metrics:
                return f"{company}{period}{'，'.join(metrics[:3])}"
            else:
                return f"已查询到{company}{period}的财务数据"
        
        elif len(companies) > 1 and len(data) <= 10:
            summary_parts = []
            for company in sorted(companies)[:5]:
                company_data = [row for row in data if row.get("stock_abbr") == company or row.get("公司简称") == company]
                if company_data:
                    row = company_data[0]
                    period = format_period(row.get("report_period", ""))
                    
                    metrics = []
                    for key, value in row.items():
                        if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                            formatted = format_value(value, key)
                            if formatted:
                                metrics.append(formatted)
                    
                    if metrics:
                        summary_parts.append(f"{company}({period}): {metrics[0]}")
            
            if summary_parts:
                return "；".join(summary_parts[:5])
            else:
                return f"共查询到{len(data)}条记录，涉及{'、'.join(companies[:5])}等{len(companies)}家公司"
        
        elif len(periods) > 1 and len(companies) == 1:
            company = companies[0]
            
            first_row = data[0]
            last_row = data[-1]
            
            first_period = format_period(first_row.get("report_period", ""))
            last_period = format_period(last_row.get("report_period", ""))
            
            metric_key = None
            for key in first_row.keys():
                if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                    if isinstance(first_row.get(key), (int, float)) and first_row.get(key) is not None:
                        metric_key = key
                        break
            
            if metric_key:
                first_val = format_value(first_row.get(metric_key), metric_key)
                last_val = format_value(last_row.get(metric_key), metric_key)
                
                if first_row.get(metric_key) and last_row.get(metric_key):
                    change = ((last_row.get(metric_key) - first_row.get(metric_key)) / abs(first_row.get(metric_key))) * 100
                    change_str = f"{'增长' if change > 0 else '下降'}{abs(change):.1f}%"
                    return f"{company}{first_period}-{last_period}：{first_val}至{last_val}，整体{change_str}"
                else:
                    return f"{company}{first_period}-{last_period}：{first_val}至{last_val}"
            else:
                return f"{company}{first_period}至{last_period}的财务数据趋势"
        
        else:
            return f"共查询到{len(data)}条记录，涉及{'、'.join(companies[:5]) if companies else '多家'}公司，时间范围涵盖{'至'.join(sorted([format_period(p) for p in periods])[:3])}"
    
    def _extract_key_findings(self, data: List[Dict]) -> List[str]:
        findings = []
        
        if not data or len(data) < 2:
            return findings
        
        numeric_cols = []
        for key in data[0].keys():
            if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                if isinstance(data[0].get(key), (int, float)):
                    numeric_cols.append(key)
        
        for col in numeric_cols[:3]:
            values = [row.get(col) for row in data if row.get(col) is not None]
            if len(values) >= 2:
                max_val = max(values)
                min_val = min(values)
                max_row = next((row for row in data if row.get(col) == max_val), {})
                min_row = next((row for row in data if row.get(col) == min_val), {})
                
                max_company = max_row.get("stock_abbr", max_row.get("公司简称", ""))
                min_company = min_row.get("stock_abbr", min_row.get("公司简称", ""))
                max_period = max_row.get("report_period", "")
                min_period = min_row.get("report_period", "")
                
                if abs(max_val) >= 100000000:
                    max_str = f"{max_val/100000000:.2f}亿元"
                    min_str = f"{min_val/100000000:.2f}亿元"
                elif abs(max_val) >= 10000:
                    max_str = f"{max_val/10000:.2f}万元"
                    min_str = f"{min_val/10000:.2f}万元"
                else:
                    max_str = f"{max_val:.2f}元"
                    min_str = f"{min_val:.2f}元"
                
                if max_company != min_company:
                    findings.append(f"**{col}对比**：{max_company}（{max_period}）最高为{max_str}，{min_company}（{min_period}）最低为{min_str}")
                else:
                    findings.append(f"**{col}趋势**：{max_company}在{max_period}达到最高值{max_str}，{min_period}为最低值{min_str}")
        
        return findings[:5]
    
    def _build_evidence_chain(self, data: List[Dict], sql: str) -> List[Dict]:
        evidence = []
        
        if data:
            for i, row in enumerate(data[:5], 1):
                company = row.get("stock_abbr", row.get("公司简称", "未知公司"))
                period = row.get("report_period", row.get("report_year", ""))
                
                key_metrics = []
                for key, value in row.items():
                    if key not in ["stock_abbr", "stock_code", "report_year", "report_period"]:
                        if isinstance(value, (int, float)) and value is not None:
                            if abs(value) >= 100000000:
                                key_metrics.append(f"{key}={value/100000000:.2f}亿元")
                            elif abs(value) >= 10000:
                                key_metrics.append(f"{key}={value/10000:.2f}万元")
                            else:
                                key_metrics.append(f"{key}={value:.2f}元")
                
                if key_metrics:
                    content = f"{company}({period}): {', '.join(key_metrics[:3])}"
                    evidence.append({
                        "type": "data_record",
                        "description": f"数据记录{i}",
                        "content": content,
                        "reliability": "高"
                    })
        
        return evidence
    
    def _build_data_table(self, data: List[Dict]) -> str:
        if not data:
            return ""
        
        field_display_names = {
            "total_operating_revenue": "营业收入(亿元)",
            "net_profit_10k_yuan": "净利润(亿元)",
            "total_profit": "利润总额(亿元)",
            "asset_total_assets": "总资产(亿元)",
            "equity_total_owners_equity": "净资产(亿元)",
            "eps": "每股收益(元)",
            "roe": "ROE(%)",
            "gross_profit_margin": "毛利率(%)",
            "net_profit_margin": "净利率(%)",
            "operating_cf_net_amount": "经营现金流(亿元)",
            "net_asset_per_share": "每股净资产(元)",
            "net_profit_excl_non_recurring": "扣非净利润(亿元)",
            "operating_cf_per_share": "每股经营现金流(元)"
        }
        
        headers = ["序号", "公司"]
        sample_row = data[0]
        
        display_keys = []
        for key in ["stock_abbr", "公司简称", "公司名称"]:
            if key in sample_row:
                break
        
        for key in ["report_period", "report_year", "报告期", "年份"]:
            if key in sample_row:
                headers.append("报告期")
                break
        
        for key in sample_row.keys():
            if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                if isinstance(sample_row.get(key), (int, float)) and sample_row.get(key) is not None:
                    display_name = field_display_names.get(key, key.replace("_", " ").title())
                    if len(display_keys) < 3:
                        headers.append(display_name)
                        display_keys.append(key)
        
        def format_period_display(period_str):
            period_upper = str(period_str).upper()
            if 'FY' in period_upper:
                return period_str.replace('FY', '年报')
            elif 'H1' in period_upper:
                return period_str.replace('H1', '半年报')
            elif any(f'Q{i}' in period_upper for i in range(1, 5)):
                quarter_map = {'Q1': '一季报', 'Q2': '二季报', 'Q3': '三季报', 'Q4': '四季报'}
                for q, name in quarter_map.items():
                    if q in period_upper:
                        return period_str.replace(q, name)
            return period_str
        
        html = ['<table style="width:100%;border-collapse:collapse;margin:10px 0;">']
        html.append('<thead><tr style="background-color:#f5f5f5;">')
        for h in headers:
            html.append(f'<th style="border:1px solid #ddd;padding:8px;text-align:left;font-weight:bold;">{h}</th>')
        html.append('</tr></thead>')
        html.append('<tbody>')
        
        for i, row in enumerate(data[:10], 1):
            html.append('<tr>')
            html.append(f'<td style="border:1px solid #ddd;padding:8px;text-align:center;">{i}</td>')
            
            company = row.get("stock_abbr", row.get("公司简称", row.get("公司名称", "-")))
            html.append(f'<td style="border:1px solid #ddd;padding:8px;"><strong>{company}</strong></td>')
            
            period_raw = row.get("report_period", row.get("report_year", "-"))
            period_display = format_period_display(period_raw)
            html.append(f'<td style="border:1px solid #ddd;padding:8px;text-align:center;">{period_display}</td>')
            
            for key in display_keys:
                value = row.get(key, "-")
                if isinstance(value, (int, float)) and value is not None:
                    if abs(value) >= 100000000:
                        formatted_value = f"{value/100000000:.2f}"
                    elif abs(value) >= 10000:
                        formatted_value = f"{value/10000:.2f}"
                    else:
                        formatted_value = f"{value:.2f}"
                    html.append(f'<td style="border:1px solid #ddd;padding:8px;text-align:right;">{formatted_value}</td>')
                else:
                    html.append(f'<td style="border:1px solid #ddd;padding:8px;">-</td>')
            
            html.append('</tr>')
        
        html.append('</tbody></table>')
        
        if len(data) > 10:
            html.append(f'<p style="color:#666;font-size:12px;margin-top:5px;">* 仅显示前10条数据，共{len(data)}条</p>')
        
        return "\n".join(html)
    
    def _build_analysis_dimensions(self, data: List[Dict], query: str) -> List[Dict]:
        dimensions = []
        
        if not data or len(data) < 2:
            return dimensions
        
        companies = {}
        for row in data:
            company = row.get("stock_abbr", row.get("公司简称", ""))
            if company:
                if company not in companies:
                    companies[company] = []
                companies[company].append(row)
        
        if len(companies) > 1:
            dimension = {
                "title": "企业维度对比",
                "items": []
            }
            
            for company, rows in list(companies.items())[:5]:
                latest_row = rows[0] if rows else {}
                metrics = []
                for key in latest_row.keys():
                    if key not in ["stock_abbr", "stock_code", "公司简称", "公司名称", "股票代码", "报告期", "年份", "季度", "report_year", "report_period"]:
                        value = latest_row.get(key)
                        if isinstance(value, (int, float)) and value is not None:
                            if abs(value) >= 100000000:
                                metrics.append(f"{key}: {value/100000000:.2f}亿元")
                            elif abs(value) >= 10000:
                                metrics.append(f"{key}: {value/10000:.2f}万元")
                
                if metrics:
                    dimension["items"].append({
                        "name": company,
                        "metrics": ", ".join(metrics[:2])
                    })
            
            if dimension["items"]:
                dimensions.append(dimension)
        
        periods = {}
        for row in data:
            period = row.get("report_period", row.get("report_year", ""))
            if period:
                if period not in periods:
                    periods[period] = []
                periods[period].append(row)
        
        if len(periods) > 1:
            sorted_periods = sorted(periods.keys())
            if len(sorted_periods) >= 2:
                dimension = {
                    "title": "时间维度趋势",
                    "trend": "上升" if len(sorted_periods) > 2 else "待分析",
                    "items": [
                        {"period": sorted_periods[0], "description": "起始期"},
                        {"period": sorted_periods[-1], "description": "最新期"}
                    ]
                }
                dimensions.append(dimension)
        
        return dimensions
    
    def _describe_methodology(self, sql: str) -> str:
        if not sql:
            return "未执行数据库查询"
        
        method = "数据查询方法："
        
        if "JOIN" in sql.upper():
            method += "多表关联查询"
        elif "GROUP BY" in sql.upper():
            method += "分组聚合查询"
        elif "ORDER BY" in sql.upper():
            method += "排序查询"
        else:
            method += "基础条件查询"
        
        method += f"，数据来源于上市公司财务报表标准化数据库"
        
        return method
    
    def _calculate_confidence(self, data: List[Dict]) -> float:
        if not data:
            return 0.0
        
        confidence = 0.6
        
        if len(data) > 0:
            confidence += 0.15
        
        if len(data) > 1:
            confidence += 0.1
        
        first_row = data[0] if data else {}
        non_null_count = sum(1 for v in first_row.values() if v is not None and v != "")
        total_count = len(first_row)
        if total_count > 0 and non_null_count / total_count > 0.7:
            confidence += 0.15
        
        return min(confidence, 0.95)
    
    def _identify_limitations(self, data: List[Dict], query: str) -> List[str]:
        limitations = []
        
        if not data:
            limitations.append("未找到匹配的财务数据")
        elif len(data) == 1:
            limitations.append("仅找到单条数据记录，缺乏横向或纵向对比")
        
        if "同比" in query or "增长" in query:
            if len(data) < 2:
                limitations.append("当前数据不足以进行同比/环比增长率计算")
        
        limitations.append("以上数据基于公开财报，可能存在会计政策调整导致的口径差异")
        
        return limitations[:3]
    
    def _generate_recommendations(self, data: List[Dict], query: str) -> List[str]:
        recommendations = []
        
        if data and len(data) > 1:
            recommendations.append("建议关注各公司指标差异背后的业务结构原因")
        
        if "趋势" in query or len(data) > 4:
            recommendations.append("建议结合行业整体趋势进行对标分析")
        
        recommendations.append("建议查阅原始财报附注以获取更详细的业务分部数据")
        
        return recommendations[:3]
    
    def _summarize_research_content(self, answer: str, sources: List[Dict]) -> str:
        if not answer:
            return "未找到相关研报内容。"
        
        source_names = [src.get("source", "") for src in sources[:3]]
        source_str = "、".join(source_names) if source_names else "相关研报"
        
        summary = answer[:600]
        
        if sources:
            summary += f"\n\n*以上核心观点综合自{len(sources)}份行业及个股研报，包括{source_str}等*"
        
        return summary
    
    def _extract_research_findings(self, sources: List[Dict]) -> List[str]:
        findings = []
        
        for i, source in enumerate(sources[:5], 1):
            highlight = source.get("highlight", "")
            if highlight:
                sentences = highlight.split("。")
                if sentences and sentences[0].strip():
                    findings.append(sentences[0].strip()[:150])
        
        return findings
    
    def _build_research_evidence(self, sources: List[Dict]) -> List[Dict]:
        evidence = []
        
        for i, source in enumerate(sources[:5], 1):
            source_path = source.get("source", "未知来源")
            highlight = source.get("highlight", "")
            
            evidence.append({
                "type": "research_report",
                "description": f"参考文献{i}",
                "content": highlight[:200],
                "source": source_path.split("/")[-1] if "/" in source_path else source_path,
                "reliability": "中高"
            })
        
        return evidence
    
    def _calculate_rag_confidence(self, sources: List[Dict]) -> float:
        if not sources:
            return 0.0
        
        confidence = 0.4
        
        if len(sources) >= 1:
            confidence += 0.15
        
        if len(sources) >= 3:
            confidence += 0.2
        
        if len(sources) >= 5:
            confidence += 0.1
        
        has_highlights = any(src.get("highlight", "") for src in sources)
        if has_highlights:
            confidence += 0.15
        
        return min(confidence, 0.9)
    
    def _identify_rag_limitations(self, sources: List[Dict]) -> List[str]:
        limitations = []
        
        if len(sources) < 3:
            limitations.append("当前检索到的研报数量有限，结论可能不够全面")
        
        limitations.append("研报观点反映的是分析师当时的判断，请注意时效性")
        limitations.append("以上信息仅供参考，不构成任何投资建议")
        
        return limitations
    
    def _generate_research_recommendations(self, sources: List[Dict]) -> List[str]:
        recommendations = []
        
        if sources:
            recommendations.append("建议阅读原始研报全文以获取完整的分析逻辑和数据支撑")
        
        recommendations.append("建议结合公司最新公告和财报数据进行交叉验证")
        recommendations.append("如有特定投资需求，建议咨询专业投资顾问")
        
        return recommendations
    
    def format_answer(self, answer: ScientificAnswer) -> str:
        """格式化答案为简洁的结构化输出"""
        parts = []

        # 核心结论 - 简洁版
        parts.append("## 核心结论\n")
        parts.append(f"{answer.summary}\n")

        # 数据表格（如果有）
        if answer.data_table:
            parts.append("\n## 数据明细\n")
            parts.append(answer.data_table)
            parts.append("\n")

        # 关键发现 - 简洁列表
        if answer.key_findings:
            parts.append("\n## 关键发现\n")
            for finding in answer.key_findings[:5]:
                parts.append(f"- {finding}\n")

        # 趋势分析（如果有维度分析）
        if answer.analysis_dimensions:
            parts.append("\n## 详细分析\n")
            for dim in answer.analysis_dimensions[:3]:
                title = dim.get('title', '')
                if title:
                    parts.append(f"\n### {title}\n")
                if dim.get('items'):
                    for item in dim['items'][:5]:
                        if 'metrics' in item:
                            parts.append(f"- **{item.get('name', '')}**: {item.get('metrics', '')}\n")
                        elif 'period' in item:
                            parts.append(f"- {item.get('period', '')}: {item.get('description', '')}\n")

        # SQL查询（折叠显示）
        if answer.sql_query:
            parts.append("\n<details>\n<summary>📊 SQL查询语句</summary>\n\n```sql\n")
            parts.append(answer.sql_query)
            parts.append("\n```\n</details>\n")

        return "".join(parts)

    def format_answer_simple(self, answer: ScientificAnswer) -> str:
        """生成最简洁的纯文本答案"""
        parts = []
        parts.append(answer.summary)

        if answer.key_findings:
            parts.append("\n\n关键发现：")
            for i, finding in enumerate(answer.key_findings[:3], 1):
                parts.append(f"\n{i}. {finding}")

        return "".join(parts)
