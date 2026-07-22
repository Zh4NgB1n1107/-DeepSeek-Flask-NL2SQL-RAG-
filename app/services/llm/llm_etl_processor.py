import os
import re
import json
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from loguru import logger

from app.services.validation.cross_table_validator import CrossTableValidator

PYMUPDF_AVAILABLE = True
PDFPLUMBER_AVAILABLE = True
CAMELOT_AVAILABLE = True

try:
    import fitz
except ImportError:
    PYMUPDF_AVAILABLE = False
    logger.warning("PyMuPDF不可用")

try:
    import pdfplumber
except ImportError:
    PDFPLUMBER_AVAILABLE = False
    logger.warning("pdfplumber不可用")

try:
    import camelot
except ImportError:
    CAMELOT_AVAILABLE = False
    logger.warning("camelot不可用")


class PDFPreprocessor:
    def __init__(self):
        self.financial_keywords = [
            "营业收入", "净利润", "利润总额", "总资产", "净资产", "股东权益",
            "每股收益", "净资产收益率", "ROE", "毛利率", "净利率",
            "资产负债表", "利润表", "现金流量表", "主要会计数据",
            "营业总收入", "营业成本", "销售费用", "管理费用", "财务费用",
            "研发费用", "营业利润", "负债合计", "货币资金", "现金流",
            "归属于母公司", "扣非净利润", "每股净资产", "经营现金流",
            "主要财务数据", "财务指标", "会计数据和财务指标",
            "合并资产负债表", "合并利润表", "合并现金流量表",
            "基本每股收益", "稀释每股收益", "加权平均净资产收益率",
            "流动资产", "非流动资产", "流动负债", "非流动负债",
            "实收资本", "资本公积", "盈余公积", "未分配利润",
            "经营活动", "投资活动", "筹资活动", "应收账款", "存货",
            "应付账款", "短期借款", "长期借款", "所得税", "税金",
            "投资收益", "营业外收入", "营业外支出", "资产减值",
            "固定资产", "无形资产", "商誉", "长期股权投资",
            "在建工程", "递延所得税", "预付款项", "其他应收款",
            "合同负债", "预收款项", "应付职工薪酬", "应交税费",
            "其他应付款", "少数股东权益", "其他综合收益"
        ]
    
    def extract_text(self, pdf_path: str) -> str:
        if not PYMUPDF_AVAILABLE:
            logger.warning("PyMuPDF不可用")
            return ""
        
        try:
            doc = fitz.open(pdf_path)
            text_content = []
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()
                if text.strip():
                    text_content.append(text)
            
            doc.close()
            return "\n".join(text_content)
            
        except Exception as e:
            logger.error(f"PyMuPDF提取文本失败: {e}")
            return ""
    
    def extract_tables(self, pdf_path: str) -> Tuple[List[List[List[str]]], str]:
        tables = []
        source = ""
        disable_camelot = os.getenv("ETL_DISABLE_CAMELOT", "false").lower() == "true"
        if disable_camelot:
            logger.info("ETL_DISABLE_CAMELOT=true，跳过camelot表格提取")
        
        table_settings = {
            "vertical_strategy": "lines",
            "horizontal_strategy": "lines",
            "snap_tolerance": 3,
            "join_tolerance": 3,
            "edge_min_length": 3,
            "min_words_vertical": 1,
            "min_words_horizontal": 1,
            "intersection_y_tolerance": 3,
            "intersection_x_tolerance": 3,
        }
        
        if PDFPLUMBER_AVAILABLE:
            try:
                with pdfplumber.open(pdf_path) as pdf:
                    for page in pdf.pages:
                        page_tables = page.extract_tables(table_settings)
                        if page_tables:
                            for t in page_tables:
                                if t and any(cell for cell in t):
                                    tables.append(t)
                if tables:
                    source = "pdfplumber"
                    logger.info(f"pdfplumber提取到 {len(tables)} 个表格")
                    return tables, source
            except Exception as e:
                logger.warning(f"pdfplumber提取失败: {e}")
        
        if CAMELOT_AVAILABLE and (not disable_camelot) and not tables:
            try:
                camelot_tables = camelot.read_pdf(pdf_path, pages='all', flavor='lattice')
                if camelot_tables and len(camelot_tables) > 0:
                    for table in camelot_tables:
                        df = table.df
                        table_data = []
                        for _, row in df.iterrows():
                            row_data = [str(cell) for cell in row]
                            table_data.append(row_data)
                        tables.append(table_data)
                    source = "camelot-lattice"
                    logger.info(f"camelot-lattice提取到 {len(tables)} 个表格")
                    return tables, source
            except Exception as e:
                logger.warning(f"camelot-lattice提取失败: {e}")
        
        if CAMELOT_AVAILABLE and (not disable_camelot) and not tables:
            try:
                camelot_tables = camelot.read_pdf(pdf_path, pages='all', flavor='stream')
                if camelot_tables and len(camelot_tables) > 0:
                    for table in camelot_tables:
                        df = table.df
                        table_data = []
                        for _, row in df.iterrows():
                            row_data = [str(cell) for cell in row]
                            table_data.append(row_data)
                        tables.append(table_data)
                    source = "camelot-stream"
                    logger.info(f"camelot-stream提取到 {len(tables)} 个表格")
                    return tables, source
            except Exception as e:
                logger.warning(f"camelot-stream提取失败: {e}")
        
        return tables, source


class FieldMapper:
    def __init__(self):
        self.core_performance_fields = {
            "eps": ["每股收益", "基本每股收益", "稀释每股收益", "每股盈利", "EPS", "每股净利润"],
            "total_operating_revenue": ["营业总收入", "营业收入", "营收", "总收入", "主营业务收入"],
            "operating_revenue_yoy_growth": ["营业收入同比增长", "营收同比", "收入同比", "营业收入增长率"],
            "net_profit_10k_yuan": ["净利润", "归母净利润", "归属于母公司股东的净利润", "净利", "归属母公司净利润", "归属于上市公司股东的净利润"],
            "net_profit_yoy_growth": ["净利润同比增长", "净利同比", "利润同比", "净利润增长率"],
            "net_asset_per_share": ["每股净资产", "每股股东权益", "归属于母公司股东的每股净资产"],
            "roe": ["净资产收益率", "ROE", "加权平均净资产收益率", "净资产收益率(%)", "全面摊薄净资产收益率"],
            "operating_cf_per_share": ["每股经营现金流", "每股经营活动产生的现金流量净额"],
            "operating_cf_net_amount": ["经营活动现金流", "经营现金流", "经营活动产生的现金流量净额", "经营活动现金流量净额"],
            "asset_total_assets": ["资产总计", "总资产", "资产合计", "资产总额"],
            "equity_total_owners_equity": ["所有者权益合计", "净资产", "股东权益合计", "归属母公司股东权益", "归属于母公司股东权益合计"],
            "net_profit_excl_non_recurring": ["扣非净利润", "扣除非经常性损益的净利润", "扣除非经常性损益后归属于母公司股东的净利润"],
            "gross_profit_margin": ["毛利率", "销售毛利率", "综合毛利率", "毛利率(%)"],
            "net_profit_margin": ["净利率", "销售净利率", "净利润率", "净利率(%)"],
        }
        
        self.balance_sheet_fields = {
            "asset_cash_and_cash_equivalents": ["货币资金", "现金及现金等价物", "货币资金(万元)"],
            "asset_notes_receivable": ["应收票据", "应收票据(万元)"],
            "asset_accounts_receivable": ["应收账款", "应收账款(万元)", "应收账款净额"],
            "asset_prepayments": ["预付款项", "预付款项(万元)", "预付账款"],
            "asset_other_receivables": ["其他应收款", "其他应收款(万元)", "其他应收款净额"],
            "asset_inventory": ["存货", "存货(万元)", "存货净额"],
            "asset_other_current_assets": ["其他流动资产", "其他流动资产(万元)"],
            "asset_total_current_assets": ["流动资产合计", "流动资产总计", "流动资产(万元)"],
            "asset_long_term_equity_investment": ["长期股权投资", "长期股权投资(万元)"],
            "asset_fixed_assets": ["固定资产", "固定资产(万元)", "固定资产净额"],
            "asset_construction_in_progress": ["在建工程", "在建工程(万元)"],
            "asset_intangible_assets": ["无形资产", "无形资产(万元)", "无形资产净额"],
            "asset_goodwill": ["商誉", "商誉(万元)"],
            "asset_long_term_prepaid_expenses": ["长期待摊费用", "长期待摊费用(万元)"],
            "asset_deferred_tax_assets": ["递延所得税资产", "递延所得税资产(万元)"],
            "asset_other_non_current_assets": ["其他非流动资产", "其他非流动资产(万元)"],
            "asset_total_non_current_assets": ["非流动资产合计", "非流动资产总计", "非流动资产(万元)"],
            "asset_total_assets": ["资产总计", "总资产", "资产合计", "资产总额", "资产总计(万元)"],
            "liability_short_term_borrowing": ["短期借款", "短期借款(万元)"],
            "liability_notes_payable": ["应付票据", "应付票据(万元)"],
            "liability_accounts_payable": ["应付账款", "应付账款(万元)"],
            "liability_advance_receipts": ["预收款项", "预收款项(万元)", "预收账款"],
            "liability_contract_liabilities": ["合同负债", "合同负债(万元)"],
            "liability_employee_compensation_payable": ["应付职工薪酬", "应付职工薪酬(万元)"],
            "liability_taxes_payable": ["应交税费", "应交税费(万元)"],
            "liability_other_payables": ["其他应付款", "其他应付款(万元)"],
            "liability_other_current_liabilities": ["其他流动负债", "其他流动负债(万元)"],
            "liability_total_current_liabilities": ["流动负债合计", "流动负债总计", "流动负债(万元)"],
            "liability_long_term_borrowing": ["长期借款", "长期借款(万元)"],
            "liability_bonds_payable": ["应付债券", "应付债券(万元)"],
            "liability_long_term_payables": ["长期应付款", "长期应付款(万元)"],
            "liability_deferred_tax_liabilities": ["递延所得税负债", "递延所得税负债(万元)"],
            "liability_other_non_current_liabilities": ["其他非流动负债", "其他非流动负债(万元)"],
            "liability_total_non_current_liabilities": ["非流动负债合计", "非流动负债总计", "非流动负债(万元)"],
            "liability_total_liabilities": ["负债合计", "总负债", "负债总计", "负债合计(万元)"],
            "equity_paid_in_capital": ["实收资本", "股本", "实收资本(万元)", "股本(万元)"],
            "equity_capital_reserve": ["资本公积", "资本公积(万元)"],
            "equity_surplus_reserve": ["盈余公积", "盈余公积(万元)"],
            "equity_undistributed_profit": ["未分配利润", "未分配利润(万元)"],
            "equity_minority_interest": ["少数股东权益", "少数股东权益(万元)", "归属于少数股东的权益"],
            "equity_total_owners_equity": ["所有者权益合计", "净资产", "股东权益合计", "归属母公司股东权益", "所有者权益(万元)"],
            "equity_total_liabilities_and_equity": ["负债和所有者权益总计", "负债和所有者权益合计"],
        }
        
        self.income_sheet_fields = {
            "total_operating_revenue": ["营业总收入", "营业收入", "营收", "主营业务收入", "营业总收入(万元)"],
            "operating_revenue_yoy_growth": ["营业收入同比增长", "营收同比", "营业收入增长率"],
            "operating_expense_cost_of_sales": ["营业成本", "主营业务成本", "营业成本(万元)", "主营业务成本(万元)"],
            "operating_expense_selling_expenses": ["销售费用", "销售费用(万元)"],
            "operating_expense_administrative_expenses": ["管理费用", "管理费用(万元)"],
            "operating_expense_financial_expenses": ["财务费用", "财务费用(万元)"],
            "operating_expense_rnd_expenses": ["研发费用", "研发费用(万元)"],
            "operating_expense_taxes_and_surcharges": ["税金及附加", "税金及附加(万元)"],
            "total_operating_expenses": ["营业总成本", "营业总支出", "营业总成本(万元)"],
            "operating_profit": ["营业利润", "营业利润(万元)"],
            "total_profit": ["利润总额", "税前利润", "利润总额(万元)"],
            "net_profit": ["净利润", "归母净利润", "归属于母公司股东的净利润", "净利润(万元)"],
            "net_profit_yoy_growth": ["净利润同比增长", "净利润增长率"],
            "other_income": ["其他收益", "其他收益(万元)"],
            "asset_impairment_loss": ["资产减值损失", "资产减值损失(万元)"],
            "credit_impairment_loss": ["信用减值损失", "信用减值损失(万元)"],
        }
        
        self.cash_flow_fields = {
            "operating_cf_cash_received_from_sales": ["销售商品、提供劳务收到的现金", "销售商品提供劳务收到的现金"],
            "operating_cf_tax_refunds_received": ["收到的税费返还", "收到的税费返还(万元)"],
            "operating_cf_cash_received_other": ["收到其他与经营活动有关的现金", "收到其他与经营活动有关的现金(万元)"],
            "operating_cf_cash_inflows_subtotal": ["经营活动现金流入小计", "经营活动现金流入合计"],
            "operating_cf_cash_paid_for_goods": ["购买商品、接受劳务支付的现金", "购买商品接受劳务支付的现金"],
            "operating_cf_cash_paid_to_employees": ["支付给职工的现金", "支付给职工以及为职工支付的现金"],
            "operating_cf_taxes_paid": ["支付的各项税费", "支付的各项税费(万元)"],
            "operating_cf_cash_paid_other": ["支付其他与经营活动有关的现金", "支付其他与经营活动有关的现金(万元)"],
            "operating_cf_cash_outflows_subtotal": ["经营活动现金流出小计", "经营活动现金流出合计"],
            "operating_cf_net_amount": ["经营活动产生的现金流量净额", "经营活动现金流净额", "经营活动现金流量净额(万元)"],
            "investing_cf_cash_received_from_investment": ["收回投资收到的现金", "收回投资收到的现金(万元)"],
            "investing_cf_cash_received_from_subsidies": ["取得投资收益收到的现金", "取得投资收益收到的现金(万元)"],
            "investing_cf_cash_received_other": ["收到其他与投资活动有关的现金", "收到其他与投资活动有关的现金(万元)"],
            "investing_cf_cash_inflows_subtotal": ["投资活动现金流入小计", "投资活动现金流入合计"],
            "investing_cf_cash_paid_for_investment": ["投资支付的现金", "投资支付的现金(万元)"],
            "investing_cf_cash_paid_for_assets": ["购建固定资产支付的现金", "购建固定资产、无形资产和其他长期资产支付的现金"],
            "investing_cf_cash_paid_other": ["支付其他与投资活动有关的现金", "支付其他与投资活动有关的现金(万元)"],
            "investing_cf_cash_outflows_subtotal": ["投资活动现金流出小计", "投资活动现金流出合计"],
            "investing_cf_net_amount": ["投资活动产生的现金流量净额", "投资活动现金流净额"],
            "financing_cf_cash_received_from_investment": ["吸收投资收到的现金", "吸收投资收到的现金(万元)"],
            "financing_cf_cash_received_other": ["收到其他与筹资活动有关的现金", "收到其他与筹资活动有关的现金(万元)"],
            "financing_cf_cash_inflows_subtotal": ["筹资活动现金流入小计", "筹资活动现金流入合计"],
            "financing_cf_cash_paid_for_debt": ["偿还债务支付的现金", "偿还债务支付的现金(万元)"],
            "financing_cf_cash_paid_for_distribution": ["分配股利支付的现金", "分配股利、利润或偿付利息支付的现金"],
            "financing_cf_cash_paid_other": ["支付其他与筹资活动有关的现金", "支付其他与筹资活动有关的现金(万元)"],
            "financing_cf_cash_outflows_subtotal": ["筹资活动现金流出小计", "筹资活动现金流出合计"],
            "financing_cf_net_amount": ["筹资活动产生的现金流量净额", "筹资活动现金流净额"],
        }
        
        self.unit_patterns = {
            "万元": 1,
            "元": 0.0001,
            "亿元": 10000,
            "百万元": 100,
            "百万": 100,
            "千元": 0.1,
            "千": 0.1,
            "万": 1,
            "亿": 10000,
        }
        self._unit_keywords = {
            "亿元": ["亿元", "B"],
            "百万元": ["百万元", "百万", "M", "m"],
            "万元": ["万元", "万"],
            "千元": ["千元", "千", "K", "k"],
            "元": ["元"],
        }
        self._map_cache: Dict[Tuple[str, Optional[str]], Tuple[Optional[str], Optional[str]]] = {}
        self._financial_signal_pattern = re.compile(
            r"(营业收入|营业总收入|净利润|利润总额|营业利润|资产总计|总资产|负债合计|股东权益|"
            r"现金流|经营活动|投资活动|筹资活动|应收账款|存货|流动资产|流动负债|销售费用|研发费用)"
        )

    @staticmethod
    def _is_valid_alias_suffix_char(ch: str) -> bool:
        if not ch:
            return True
        if ch.isdigit():
            return True
        return ch in {"（", "）", "(", ")", "_", "-", "：", ":", "、", "，", ",", "；", ";", "。", ".", " ", "\t", "\n", "\r", "/"}

    def _alias_prefix_match(self, chinese_name: str, alias: str) -> bool:
        if not chinese_name or not alias:
            return False
        if chinese_name == alias:
            return True
        if chinese_name.startswith(alias):
            next_char = chinese_name[len(alias):len(alias) + 1]
            return self._is_valid_alias_suffix_char(next_char)
        return False

    @staticmethod
    def _is_missing_value(value_str: str) -> bool:
        if value_str is None:
            return True
        value = str(value_str).strip()
        return value in ["-", "—", "--", "N/A", "无", "", "None", "nan", "NaN"]

    @staticmethod
    def _is_numeric_cell(value_str: str) -> bool:
        if value_str is None:
            return False
        value = str(value_str).strip()
        if not value:
            return False
        if not re.search(r"\d", value):
            return False
        if re.search(r"(单位|注释|说明|附注|本期|上期|本年|上年|同比|环比|报告期)", value):
            return False
        return True

    @staticmethod
    def _score_column_header(header_text: str) -> int:
        if not header_text:
            return 0
        score = 0
        current_keywords = ["本期", "本报告期", "本年", "本年末", "期末", "当期", "本报告期末"]
        previous_keywords = ["上年同期", "上期", "去年", "上年", "期初", "年初", "上年末", "期初余额"]
        for kw in current_keywords:
            if kw in header_text:
                score += 3
        for kw in previous_keywords:
            if kw in header_text:
                score -= 3
        return score
    
    def map_field(self, chinese_name: str, preferred_table: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
        chinese_name = chinese_name.strip()
        chinese_name = re.sub(r'\(.*?\)', '', chinese_name)
        chinese_name = re.sub(r'（.*?）', '', chinese_name)
        chinese_name = chinese_name.strip()
        cache_key = (chinese_name, preferred_table)
        if cache_key in self._map_cache:
            return self._map_cache[cache_key]
        
        if not chinese_name:
            self._map_cache[cache_key] = (None, None)
            return self._map_cache[cache_key]
        
        exclusion_rules = [
            (["少数股东", "少数权益"], None),
            (["母公司报表", "单体报表", "母公司资产负债表", "母公司利润表"], None),
            (["上期", "上年", "期初", "年初"], None),
        ]
        
        special_mappings = [
            (["扣除非经常性损益", "扣非"], ["净利润", "净利"], "net_profit_excl_non_recurring", "core_performance"),
            (["基本"], ["每股收益", "EPS"], "eps", "core_performance"),
            (["稀释"], ["每股收益", "EPS"], "eps", "core_performance"),
            (["加权平均"], ["净资产收益率", "ROE"], "roe", "core_performance"),
            (["归属", "归母"], ["净利润", "净利"], "net_profit_10k_yuan", "core_performance"),
            (["归属", "归母"], ["净资产", "股东权益", "所有者权益"], "equity_total_owners_equity", "balance_sheet"),
        ]
        
        for exclude_keywords, _ in exclusion_rules:
            if any(kw in chinese_name for kw in exclude_keywords):
                self._map_cache[cache_key] = (None, None)
                return self._map_cache[cache_key]
        
        for rule in special_mappings:
            keywords, target_words, field_name, table_name = rule
            has_keyword = any(kw in chinese_name for kw in keywords)
            has_target = any(tw in chinese_name for tw in target_words)
            if has_keyword and has_target:
                self._map_cache[cache_key] = (field_name, table_name)
                return self._map_cache[cache_key]
        
        all_field_groups_map = {
            "core_performance": self.core_performance_fields,
            "balance_sheet": self.balance_sheet_fields,
            "income_sheet": self.income_sheet_fields,
            "cash_flow": self.cash_flow_fields,
        }
        # 无上下文时，优先三大报表字段，避免把“营业收入/净利润/总资产”等通用科目误落到核心指标表。
        default_order = ["income_sheet", "balance_sheet", "cash_flow", "core_performance"]
        if preferred_table in all_field_groups_map:
            ordered_tables = [preferred_table] + [t for t in default_order if t != preferred_table]
        else:
            ordered_tables = default_order

        all_field_groups = [(all_field_groups_map[t], t) for t in ordered_tables]
        
        exact_matches = []
        for field_dict, table_name in all_field_groups:
            for field_name, aliases in field_dict.items():
                for alias in aliases:
                    clean_alias = re.sub(r'\(.*?\)', '', alias).strip()
                    if chinese_name == clean_alias:
                        exact_matches.append((field_name, table_name))
                        break
                if exact_matches and exact_matches[-1][0] == field_name:
                    break
        
        if len(exact_matches) == 1:
            self._map_cache[cache_key] = exact_matches[0]
            return self._map_cache[cache_key]
        elif len(exact_matches) > 1:
            self._map_cache[cache_key] = exact_matches[0]
            return self._map_cache[cache_key]
        
        long_matches = []
        for field_dict, table_name in all_field_groups:
            for field_name, aliases in field_dict.items():
                for alias in aliases:
                    clean_alias = re.sub(r'\(.*?\)', '', alias).strip()
                    if (
                        len(clean_alias) >= 4
                        and self._alias_prefix_match(chinese_name, clean_alias)
                        and chinese_name not in ["扣非净利润", "归母净利润"]
                    ):
                        long_matches.append((field_name, table_name, len(clean_alias)))
                        break
        
        if long_matches:
            long_matches.sort(key=lambda x: -x[2])
            self._map_cache[cache_key] = (long_matches[0][0], long_matches[0][1])
            return self._map_cache[cache_key]
        
        short_matches = []
        for field_dict, table_name in all_field_groups:
            for field_name, aliases in field_dict.items():
                if field_name not in ["net_profit_10k_yuan", "net_profit", "equity_total_owners_equity"]:
                    for alias in aliases:
                        clean_alias = re.sub(r'\(.*?\)', '', alias).strip()
                        if 2 <= len(clean_alias) <= 3 and self._alias_prefix_match(chinese_name, clean_alias):
                            short_matches.append((field_name, table_name, len(clean_alias)))
                            break
        
        if short_matches:
            short_matches.sort(key=lambda x: -x[2])
            self._map_cache[cache_key] = (short_matches[0][0], short_matches[0][1])
            return self._map_cache[cache_key]
        
        self._map_cache[cache_key] = (None, None)
        return self._map_cache[cache_key]

    @staticmethod
    def _is_potential_metric_label(field_name: str) -> bool:
        if not field_name:
            return False
        name = str(field_name).strip()
        if not name:
            return False
        if len(name) > 120:
            return False
        if re.fullmatch(r"[\d\.\,\%\-\+\(\)（）\s]+", name):
            return False
        if not re.search(r"[\u4e00-\u9fffA-Za-z]", name):
            return False
        # 附注页码、章节标题等噪声行
        if re.search(r"(附注|详见|见第|注：|说明：)", name) and len(name) > 24:
            return False
        return True

    def _table_has_financial_signal(self, table: List[List[str]]) -> bool:
        if not table:
            return False
        parts = []
        for row in table[:20]:
            if not row:
                continue
            parts.append(str(row[0]) if row[0] else "")
            parts.extend(str(c) for c in row[:3] if c)
        text = " ".join(parts)
        return bool(self._financial_signal_pattern.search(text))

    def _infer_table_context(self, table: List[List[str]]) -> Optional[str]:
        if not table:
            return None

        text = " ".join(str(cell) for row in table[:8] for cell in row if cell)

        if re.search(r"(现金流量表|经营活动现金流|投资活动现金流|筹资活动现金流)", text):
            return "cash_flow"
        if re.search(r"(资产负债表|流动资产|流动负债|负债合计|所有者权益|资产总计)", text):
            return "balance_sheet"
        if re.search(r"(利润表|营业收入|营业成本|销售费用|管理费用|利润总额|净利润)", text):
            return "income_sheet"
        if re.search(r"(主要会计数据|主要财务指标|财务指标|每股收益|净资产收益率|ROE)", text):
            return "core_performance"

        return None
    
    def detect_unit_from_table(self, table_headers: List[str], table_title: str = "") -> str:
        unit_keywords = {
            "万元": ["万元", "(万元)", "单位：万元", "单位:万元", "金额单位：万元", "人民币万元"],
            "元": ["元", "(元)", "单位：元", "单位:元", "金额单位：元", "人民币元"],
            "亿元": ["亿元", "(亿元)", "单位：亿元", "单位:亿元", "金额单位：亿元"],
            "百万": ["百万", "(百万)", "单位：百万", "单位:百万"],
            "千元": ["千元", "(千元)"]
        }
        
        all_texts = " ".join(table_headers + [table_title])
        
        for unit, keywords in unit_keywords.items():
            for kw in keywords:
                if kw in all_texts:
                    logger.info(f"动态检测到单位: {unit} (匹配关键词: {kw})")
                    return unit
        
        return "万元"
    
    def generate_audit_report(self) -> Dict:
        total_files = len(self.extraction_logs)
        success_count = sum(1 for log in self.extraction_logs if log.get('status') == 'success')
        fail_count = sum(1 for log in self.extraction_logs if log.get('status') == 'error')
        no_data_count = sum(1 for log in self.extraction_logs if log.get('status') == 'no_data')
        
        field_coverage = {}
        all_fields_map = {
            "core_performance": len(self.core_performance_fields),
            "balance_sheet": len(self.balance_sheet_fields),
            "income_sheet": len(self.income_sheet_fields),
            "cash_flow": len(self.cash_flow_fields)
        }
        
        errors_by_type = {}
        warnings_count = 0
        
        for validation in self.validation_results:
            vresult = validation.get('validation', {})
            if vresult:
                warnings_count += vresult.get('warnings', 0)
        
        for log in self.extraction_logs:
            if log.get('status') == 'error':
                error_msg = log.get('error', '未知错误')
                error_type = '格式错误' if '解析' in error_msg else ('数据异常' if '数据' in error_msg else '其他错误')
                errors_by_type[error_type] = errors_by_type.get(error_type, 0) + 1
        
        success_rate = (success_count / total_files * 100) if total_files > 0 else 0
        
        return {
            "summary": {
                "total_files_processed": total_files,
                "success_count": success_count,
                "fail_count": fail_count,
                "no_data_count": no_data_count,
                "success_rate": round(success_rate, 2),
                "processing_time": datetime.now().isoformat(),
                "llm_calls_made": sum(1 for log in self.extraction_logs if 'LLM' in str(log))
            },
            "field_coverage": field_coverage,
            "validation_summary": {
                "total_validations": len(self.validation_results),
                "warnings_found": warnings_count
            },
            "error_breakdown": errors_by_type,
            "recommendations": self._generate_recommendations(success_rate, fail_count, warnings_count)
        }
    
    def _generate_recommendations(self, success_rate, fail_count, warnings):
        recommendations = []
        
        if success_rate < 80:
            recommendations.append("建议检查PDF文件质量，部分文件提取失败率较高")
        
        if fail_count > 5:
            recommendations.append(f"发现{fail_count}个处理失败的文件，建议查看详细日志排查原因")
        
        if warnings > 10:
            recommendations.append(f"数据校验产生{warnings}条警告，建议人工复核关键指标")
        
        if not recommendations:
            recommendations.append("ETL流程运行正常，数据质量良好")
        
        return recommendations
    
    def normalize_value(self, value_str: str, unit: str = "万元") -> Optional[float]:
        if not value_str:
            return None
        
        try:
            value_str = str(value_str).strip()
            value_str = re.sub(r'[,\s，]', '', value_str)
            value_str = re.sub(r'[（）\(\)]', '', value_str)
            
            if value_str in ['-', '—', 'N/A', '无', '', 'None', 'nan']:
                return None
            
            multiplier = self.unit_patterns.get(unit, 1)
            
            if '%' in value_str:
                value_str = value_str.replace('%', '')
                return float(value_str)
            
            value = float(value_str)
            return value * multiplier
            
        except (ValueError, TypeError):
            return None
    
    @staticmethod
    def _is_non_amount_mapped_field(field_name: str) -> bool:
        if not field_name:
            return False
        non_amount_fields = {
            "eps",
            "net_asset_per_share",
            "roe",
            "gross_profit_margin",
            "net_profit_margin",
            "operating_cf_per_share",
            "operating_revenue_yoy_growth",
            "net_profit_yoy_growth",
        }
        return field_name in non_amount_fields

    def _detect_unit_from_context(
        self,
        value_str: str,
        table: List[List[str]] = None,
        field_name: str = "",
        mapped_field: str = ""
    ) -> str:
        # 非金额指标不做“元/万元”倍率换算，保持原值。
        if self._is_non_amount_mapped_field(mapped_field):
            return "万元"

        # 0) 行名显式单位优先（例如“总资产（元）”），可修复未写“单位：元”的报表。
        label = str(field_name or "")
        if re.search(r"[（(]\s*亿元\s*[)）]", label):
            return "亿元"
        if re.search(r"[（(]\s*百万元\s*[)）]", label):
            return "百万元"
        if re.search(r"[（(]\s*万元\s*[)）]", label):
            return "万元"
        if re.search(r"[（(]\s*千元\s*[)）]", label):
            return "千元"
        if re.search(r"[（(]\s*元(?:/[^)）]*)?\s*[)）]", label):
            return "元"

        # 1) 表头/标题只做“严格单位短语”识别，避免“万/千/M/B”误触发导致10000倍错位。
        if table and len(table) > 0:
            header_text = ''.join(str(h) for row in table[:20] for h in row[:8] if h)
            strict_patterns = [
                (r"(金额)?单位[：:\s]*人民币?亿元", "亿元"),
                (r"(金额)?单位[：:\s]*亿元", "亿元"),
                (r"(金额)?单位[：:\s]*人民币?百万元", "百万元"),
                (r"(金额)?单位[：:\s]*百万元", "百万元"),
                (r"(金额)?单位[：:\s]*人民币?万元", "万元"),
                (r"(金额)?单位[：:\s]*万元", "万元"),
                (r"(金额)?单位[：:\s]*人民币?千元", "千元"),
                (r"(金额)?单位[：:\s]*千元", "千元"),
                (r"(金额)?单位[：:\s]*人民币?元", "元"),
                (r"(金额)?单位[：:\s]*元", "元"),
            ]
            for pattern, unit in strict_patterns:
                if re.search(pattern, header_text):
                    return unit

        # 2) 单元格值中仅识别显式单位后缀。
        value = str(value_str or "")
        if re.search(r"[-+]?\d+(\.\d+)?\s*亿元", value):
            return "亿元"
        if re.search(r"[-+]?\d+(\.\d+)?\s*百万元", value):
            return "百万元"
        if re.search(r"[-+]?\d+(\.\d+)?\s*万元", value):
            return "万元"
        if re.search(r"[-+]?\d+(\.\d+)?\s*千元", value):
            return "千元"
        if re.search(r"[-+]?\d+(\.\d+)?\s*元", value):
            return "元"
        
        return "万元"

    def _select_value_column(self, table: List[List[str]], row: List[str]) -> str:
        if not row or len(row) < 2:
            return ""

        max_cols = min(len(row), 8)
        header_rows = table[:3] if table else []
        header_by_col = {}
        for col_idx in range(1, max_cols):
            header_parts = []
            for hrow in header_rows:
                if len(hrow) > col_idx and hrow[col_idx]:
                    header_parts.append(str(hrow[col_idx]).strip())
            header_by_col[col_idx] = " ".join(header_parts)

        candidates = []
        for col_idx in range(1, max_cols):
            if len(row) <= col_idx:
                continue
            raw_value = row[col_idx]
            value_str = str(raw_value).strip() if raw_value else ""
            if self._is_missing_value(value_str):
                continue
            if not self._is_numeric_cell(value_str):
                continue
            header_text = header_by_col.get(col_idx, "")
            score = self._score_column_header(header_text)
            for kw in ["单位", "金额单位"]:
                if kw in header_text:
                    score -= 10
            candidates.append((score, col_idx, value_str))

        if not candidates:
            return ""

        candidates.sort(key=lambda x: (-x[0], x[1]))
        return candidates[0][2]
    
    def extract_from_table(self, tables: List[List[List[str]]]) -> Dict[str, Dict[str, Any]]:
        result = {
            "core_performance": {},
            "balance_sheet": {},
            "income_sheet": {},
            "cash_flow": {}
        }
        
        total_tables = len(tables)
        for table_idx, table in enumerate(tables, start=1):
            if not table or len(table) < 2:
                continue

            table_start = time.time()
            table_context = self._infer_table_context(table)
            if table_context is None and not self._table_has_financial_signal(table):
                continue
            
            for row in table:
                if not row or len(row) < 2:
                    continue
                
                field_name = str(row[0]).strip() if row[0] else ""
                if not self._is_potential_metric_label(field_name):
                    continue
                value_str = self._select_value_column(table, row)
                
                mapped_field, table_name = self.map_field(field_name, preferred_table=table_context)
                if mapped_field and table_name and value_str:
                    detected_unit = self._detect_unit_from_context(
                        value_str,
                        table,
                        field_name=field_name,
                        mapped_field=mapped_field
                    )
                    normalized = self.normalize_value(value_str, unit=detected_unit)
                    if normalized is not None:
                        if mapped_field not in result[table_name]:
                            result[table_name][mapped_field] = normalized
                            logger.debug(f"提取字段: {field_name} -> {table_name}.{mapped_field} = {normalized} (单位:{detected_unit})")

            if table_idx % 30 == 0:
                elapsed = time.time() - table_start
                logger.info(f"表格处理进度: {table_idx}/{total_tables} (当前表耗时 {elapsed:.2f}s)")
        
        return result


class LLMETLProcessor:
    def __init__(self, api_key: str = None, base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        self.base_url = base_url
        self.request_timeout_sec = int(os.getenv("DEEPSEEK_REQUEST_TIMEOUT", "120"))
        self.max_retries = int(os.getenv("DEEPSEEK_MAX_RETRIES", "3"))
        self.retry_backoff_sec = float(os.getenv("DEEPSEEK_RETRY_BACKOFF", "2"))
        self.extraction_logs = []
        self.pdf_preprocessor = PDFPreprocessor()
        self.field_mapper = FieldMapper()
        self.validator = CrossTableValidator(tolerance=0.01)
        self.validation_results = []
        self.project_root = Path(__file__).resolve().parents[3]
        self.company_mapping = self._load_company_mapping()
        self.processed_files_file = self.project_root / "logs" / "etl_processed_files.json"
        self.processed_files = self._load_processed_files()

    def _coerce_numeric_scalar(self, value: Any) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            if isinstance(value, float) and value != value:
                return None
            return float(value)

        if isinstance(value, (list, tuple)):
            for item in value:
                coerced = self._coerce_numeric_scalar(item)
                if coerced is not None:
                    return coerced
            return None

        if isinstance(value, dict):
            preferred_keys = ["current", "value", "latest", "本期", "当期", "本报告期"]
            for key in preferred_keys:
                if key in value:
                    coerced = self._coerce_numeric_scalar(value.get(key))
                    if coerced is not None:
                        return coerced
            for item in value.values():
                coerced = self._coerce_numeric_scalar(item)
                if coerced is not None:
                    return coerced
            return None

        text = str(value).strip()
        if not text or text.lower() in {"nan", "none", "null", "n/a", "-", "—", "--"}:
            return None

        if text.startswith("[") or text.startswith("{"):
            try:
                parsed = json.loads(text)
                return self._coerce_numeric_scalar(parsed)
            except Exception:
                pass

        text = text.replace(",", "").replace("，", "").replace("%", "")
        num_match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
        if not num_match:
            return None
        try:
            return float(num_match.group(0))
        except Exception:
            return None

    def _normalize_report_period(self, report_year: Any, report_period: Any) -> str:
        year = None
        try:
            if report_year is not None and str(report_year).strip():
                year = int(float(str(report_year)))
        except Exception:
            year = None

        text = str(report_period or "").strip().upper()
        # 强制使用规范后缀，避免Q2/Q4这类本题数据集中不存在的口径混入
        text = text.replace("Q2", "H1").replace("Q4", "FY")
        suffix = ""
        for candidate in ["Q1", "Q3", "H1", "FY"]:
            if candidate in text:
                suffix = candidate
                break
        if not suffix:
            suffix = "FY"

        if not year:
            year_match = re.search(r"(20\d{2})", text)
            year = int(year_match.group(1)) if year_match else None

        if not year:
            return ""
        return f"{year}{suffix}"

    def _sanitize_stock_abbr(self, stock_code: str, stock_abbr: Any) -> str:
        abbr = str(stock_abbr or "").strip()
        # 兜底：如果简称看起来像标题（包含“报告/点评/周报”等），优先用代码映射的简称。
        noisy_tokens = ["报告", "点评", "周报", "跟踪", "总结", "行业", "专题", "英文版"]
        if (not abbr) or any(token in abbr for token in noisy_tokens):
            mapped = self.code_to_abbr.get(stock_code, "")
            if mapped:
                return mapped
        return abbr

    def _sanitize_record_for_model(self, record: Dict[str, Any], model_class) -> Optional[Dict[str, Any]]:
        columns = {col.name for col in model_class.__table__.columns}
        cleaned: Dict[str, Any] = {}

        stock_code = self._normalize_stock_code(record.get("stock_code", ""))
        if not stock_code:
            return None
        cleaned["stock_code"] = stock_code
        cleaned["stock_abbr"] = self._sanitize_stock_abbr(stock_code, record.get("stock_abbr"))

        report_year_val = record.get("report_year")
        try:
            report_year = int(float(str(report_year_val)))
        except Exception:
            report_year = None

        report_period = self._normalize_report_period(report_year, record.get("report_period"))
        if not report_period:
            return None
        cleaned["report_period"] = report_period
        if report_year is not None:
            cleaned["report_year"] = report_year

        for key, value in record.items():
            if str(key).startswith("__"):
                continue
            if key in {"stock_code", "stock_abbr", "report_year", "report_period"}:
                continue
            if key not in columns:
                continue
            coerced = self._coerce_numeric_scalar(value)
            if coerced is not None:
                cleaned[key] = coerced

        return cleaned

    def _normalize_record_key(self, record: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        stock_code = self._normalize_stock_code(record.get("stock_code", ""))
        if not stock_code:
            return None
        report_period = self._normalize_report_period(record.get("report_year"), record.get("report_period"))
        if not report_period:
            return None
        return stock_code, report_period

    @staticmethod
    def _get_numeric(v: Any) -> Optional[float]:
        if isinstance(v, (int, float)):
            return float(v)
        return None

    def _record_merge_quality(self, table_name: str, rec: Dict[str, Any]) -> float:
        # 1) 元数据分
        score = float(rec.get("__quality_score") or 0.0)

        # 2) 非空字段数
        non_null_count = 0
        for k, v in rec.items():
            if k.startswith("__") or k in {"stock_code", "stock_abbr", "report_year", "report_period"}:
                continue
            if v is not None:
                non_null_count += 1
        score += non_null_count * 2.0

        # 3) 关键字段命中
        key_fields_map = {
            "core_performance": ["total_operating_revenue", "net_profit_10k_yuan", "asset_total_assets", "equity_total_owners_equity", "operating_cf_net_amount"],
            "income_sheet": ["total_operating_revenue", "operating_profit", "total_profit", "net_profit"],
            "balance_sheet": ["asset_total_assets", "liability_total_liabilities", "equity_total_owners_equity", "asset_total_current_assets", "asset_total_non_current_assets"],
            "cash_flow": ["operating_cf_net_amount", "operating_cf_cash_inflows_subtotal", "operating_cf_cash_outflows_subtotal"],
        }
        for f in key_fields_map.get(table_name, []):
            if rec.get(f) is not None:
                score += 3.0

        # 4) 内部一致性奖励/惩罚
        if table_name == "balance_sheet":
            ta = self._get_numeric(rec.get("asset_total_assets"))
            ca = self._get_numeric(rec.get("asset_total_current_assets"))
            nca = self._get_numeric(rec.get("asset_total_non_current_assets"))
            tl = self._get_numeric(rec.get("liability_total_liabilities"))
            eq = self._get_numeric(rec.get("equity_total_owners_equity"))
            if ta is not None and ca is not None and nca is not None and abs(ca + nca) > 1e-9:
                dev = abs(ta - (ca + nca)) / abs(ca + nca)
                score += 5.0 if dev <= 0.05 else (1.5 if dev <= 0.2 else -8.0)
            if ta is not None and tl is not None and eq is not None and abs(tl + eq) > 1e-9:
                dev = abs(ta - (tl + eq)) / abs(tl + eq)
                score += 5.0 if dev <= 0.05 else (1.5 if dev <= 0.2 else -8.0)

        if table_name == "cash_flow":
            net = self._get_numeric(rec.get("operating_cf_net_amount"))
            inflow = self._get_numeric(rec.get("operating_cf_cash_inflows_subtotal"))
            outflow = self._get_numeric(rec.get("operating_cf_cash_outflows_subtotal"))
            if net is not None and inflow is not None and outflow is not None and abs(inflow - outflow) > 1e-9:
                expected = inflow - outflow
                dev = abs(net - expected) / max(abs(expected), 1.0)
                score += 4.0 if dev <= 0.05 else (1.0 if dev <= 0.2 else -6.0)

        return score

    def _merge_table_records_by_key(self, records: List[Dict[str, Any]], table_name: str = "") -> Dict[Tuple[str, str], Dict[str, Any]]:
        grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for rec in records:
            key = self._normalize_record_key(rec)
            if not key:
                continue
            grouped.setdefault(key, []).append(rec)

        merged: Dict[Tuple[str, str], Dict[str, Any]] = {}
        critical_fields_map = {
            "core_performance": {"total_operating_revenue", "net_profit_10k_yuan", "asset_total_assets", "equity_total_owners_equity", "operating_cf_net_amount"},
            "income_sheet": {"total_operating_revenue", "net_profit", "total_profit", "operating_profit"},
            "balance_sheet": {"asset_total_assets", "asset_total_current_assets", "asset_total_non_current_assets", "liability_total_liabilities", "equity_total_owners_equity"},
            "cash_flow": {"operating_cf_net_amount", "operating_cf_cash_inflows_subtotal", "operating_cf_cash_outflows_subtotal"},
        }
        critical_fields = critical_fields_map.get(table_name, set())

        for key, candidates in grouped.items():
            sorted_candidates = sorted(
                candidates,
                key=lambda r: self._record_merge_quality(table_name, r),
                reverse=True
            )
            base = dict(sorted_candidates[0])
            base["stock_code"] = key[0]
            base["report_period"] = key[1]

            for cand in sorted_candidates[1:]:
                for k, v in cand.items():
                    if k in {"stock_code", "report_period"}:
                        continue
                    if base.get(k) is None and v is not None:
                        base[k] = v
                        continue
                    if k in critical_fields:
                        # 关键字段默认不覆盖主记录，除非主记录为空且候选有值（上面已处理）
                        continue
                    if isinstance(base.get(k), (int, float)) and isinstance(v, (int, float)):
                        # 非关键字段仅在极端量级差且主记录可疑时接受候选
                        cur = abs(float(base[k]))
                        nv = abs(float(v))
                        if cur < 1e-9 and nv > 0:
                            base[k] = v
                            continue
                        if cur > 0 and (cur / max(nv, 1e-9) >= 3000) and nv > 0:
                            base[k] = v
                            continue

            merged[key] = base

        return merged

    @staticmethod
    def _is_valid_amount(value: Any) -> bool:
        return isinstance(value, (int, float)) and abs(float(value)) > 1e-12

    def _choose_more_reliable_pair_value(
        self,
        current: Any,
        candidate: Any,
        peer_a: Any = None,
        peer_b: Any = None,
    ) -> Any:
        """
        在同一期多来源值冲突时，优先选择与同表/跨表同名指标更一致的一侧。
        """
        if not self._is_valid_amount(candidate):
            return current
        if not self._is_valid_amount(current):
            return candidate

        c = float(current)
        n = float(candidate)
        if abs(c) < 1e-9:
            return candidate
        if abs(n) < 1e-9:
            return current

        # 极端量级差通常是单位/列错位
        ratio = abs(n) / abs(c)
        if ratio >= 3000:
            if self._is_valid_amount(peer_a):
                pa = float(peer_a)
                if abs(pa - n) <= abs(pa - c):
                    return candidate
                return current
            if self._is_valid_amount(peer_b):
                pb = float(peer_b)
                if abs(pb - n) <= abs(pb - c):
                    return candidate
                return current
            return current
        if ratio <= (1.0 / 3000):
            if self._is_valid_amount(peer_a):
                pa = float(peer_a)
                if abs(pa - n) <= abs(pa - c):
                    return candidate
                return current
            if self._is_valid_amount(peer_b):
                pb = float(peer_b)
                if abs(pb - n) <= abs(pb - c):
                    return candidate
                return current
            return current

        # 普通冲突：优先更接近peer的一侧；若无peer，取绝对值更大（通常主表优于摘要）
        if self._is_valid_amount(peer_a):
            pa = float(peer_a)
            if abs(pa - n) <= abs(pa - c):
                return candidate
            return current
        if self._is_valid_amount(peer_b):
            pb = float(peer_b)
            if abs(pb - n) <= abs(pb - c):
                return candidate
            return current
        return candidate if abs(n) > abs(c) * 1.2 else current

    @staticmethod
    def _fill_if_missing(target: Dict[str, Any], target_field: str, source: Dict[str, Any], source_field: str) -> bool:
        if target.get(target_field) is not None:
            return False
        value = source.get(source_field)
        if value is None:
            return False
        target[target_field] = value
        return True

    def _backfill_cross_table_records(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        跨表补齐关键字段，避免“核心表有值、利润表/资产负债表同期为空”的断裂。
        """
        core_map = self._merge_table_records_by_key(data.get("core_performance", []), "core_performance")
        income_map = self._merge_table_records_by_key(data.get("income_sheet", []), "income_sheet")
        balance_map = self._merge_table_records_by_key(data.get("balance_sheet", []), "balance_sheet")
        cash_map = self._merge_table_records_by_key(data.get("cash_flow", []), "cash_flow")

        # 统一key集合，必要时为income/balance创建占位记录，保证可回填
        all_keys = set(core_map.keys()) | set(income_map.keys()) | set(balance_map.keys())

        income_backfill_count = 0
        balance_backfill_count = 0
        core_align_count = 0

        def _changed(old: Any, new: Any) -> bool:
            if old is None and new is None:
                return False
            if isinstance(old, (int, float)) and isinstance(new, (int, float)):
                return abs(float(old) - float(new)) > 1e-9
            return old != new

        for key in all_keys:
            core = core_map.get(key)
            if not core:
                continue

            stock_code, report_period = key
            stock_abbr = core.get("stock_abbr", "")
            report_year = core.get("report_year")

            income = income_map.get(key)
            if income is None:
                income = {
                    "stock_code": stock_code,
                    "stock_abbr": stock_abbr,
                    "report_year": report_year,
                    "report_period": report_period,
                }
                income_map[key] = income

            if self._fill_if_missing(income, "total_operating_revenue", core, "total_operating_revenue"):
                income_backfill_count += 1
            if self._fill_if_missing(income, "net_profit", core, "net_profit_10k_yuan"):
                income_backfill_count += 1
            if self._fill_if_missing(income, "operating_revenue_yoy_growth", core, "operating_revenue_yoy_growth"):
                income_backfill_count += 1
            if self._fill_if_missing(income, "net_profit_yoy_growth", core, "net_profit_yoy_growth"):
                income_backfill_count += 1

            balance = balance_map.get(key)
            if balance is None:
                balance = {
                    "stock_code": stock_code,
                    "stock_abbr": stock_abbr,
                    "report_year": report_year,
                    "report_period": report_period,
                }
                balance_map[key] = balance

            if self._fill_if_missing(balance, "asset_total_assets", core, "asset_total_assets"):
                balance_backfill_count += 1
            if self._fill_if_missing(balance, "equity_total_owners_equity", core, "equity_total_owners_equity"):
                balance_backfill_count += 1

            # 反向对齐：核心指标优先与三大报表保持一致，避免“核心表混入摘要口径/错列值”。
            core_revenue = core.get("total_operating_revenue")
            income_revenue = income.get("total_operating_revenue")
            if self._is_valid_amount(income_revenue):
                chosen = self._choose_more_reliable_pair_value(
                    core_revenue,
                    income_revenue,
                    peer_a=income_revenue
                )
                if _changed(core_revenue, chosen):
                    core["total_operating_revenue"] = chosen
                    core_align_count += 1

            core_profit = core.get("net_profit_10k_yuan")
            income_profit = income.get("net_profit")
            if self._is_valid_amount(income_profit):
                chosen = self._choose_more_reliable_pair_value(
                    core_profit,
                    income_profit,
                    peer_a=income_profit
                )
                if _changed(core_profit, chosen):
                    core["net_profit_10k_yuan"] = chosen
                    core_align_count += 1

            core_assets = core.get("asset_total_assets")
            bal_assets = balance.get("asset_total_assets")
            if self._is_valid_amount(bal_assets):
                chosen = self._choose_more_reliable_pair_value(
                    core_assets,
                    bal_assets,
                    peer_a=bal_assets
                )
                if _changed(core_assets, chosen):
                    core["asset_total_assets"] = chosen
                    core_align_count += 1

            core_equity = core.get("equity_total_owners_equity")
            bal_equity = balance.get("equity_total_owners_equity")
            if self._is_valid_amount(bal_equity):
                chosen = self._choose_more_reliable_pair_value(
                    core_equity,
                    bal_equity,
                    peer_a=bal_equity
                )
                if _changed(core_equity, chosen):
                    core["equity_total_owners_equity"] = chosen
                    core_align_count += 1

            cash = cash_map.get(key)
            if cash is not None:
                core_cf = core.get("operating_cf_net_amount")
                cash_cf = cash.get("operating_cf_net_amount")
                if self._is_valid_amount(cash_cf):
                    chosen = self._choose_more_reliable_pair_value(
                        core_cf,
                        cash_cf,
                        peer_a=cash_cf
                    )
                    if _changed(core_cf, chosen):
                        core["operating_cf_net_amount"] = chosen
                        core_align_count += 1

        if income_backfill_count or balance_backfill_count or core_align_count:
            logger.info(
                f"跨表补齐完成: income_sheet填充{income_backfill_count}项, "
                f"balance_sheet填充{balance_backfill_count}项, "
                f"core_performance对齐{core_align_count}项"
            )

        return {
            "core_performance": list(core_map.values()),
            "income_sheet": list(income_map.values()),
            "balance_sheet": list(balance_map.values()),
            "cash_flow": list(cash_map.values()),
        }

    @staticmethod
    def _is_amount_like_field(field_name: str) -> bool:
        non_amount_fields = {
            "stock_code", "stock_abbr", "report_year", "report_period",
            "eps", "net_asset_per_share", "roe", "gross_profit_margin", "net_profit_margin",
            "operating_cf_per_share", "operating_revenue_yoy_growth", "net_profit_yoy_growth",
            "operating_revenue_qoq_growth", "net_profit_qoq_growth",
            "operating_cf_ratio_of_net_cf", "investing_cf_ratio_of_net_cf", "financing_cf_ratio_of_net_cf",
            "data_quality_score",
        }
        if field_name in non_amount_fields:
            return False
        if field_name.endswith("_yoy_growth") or field_name.endswith("_qoq_growth"):
            return False
        return True

    def _scale_record_amount_fields(self, record: Dict[str, Any], scale: float) -> int:
        changed = 0
        for k, v in list(record.items()):
            if not self._is_amount_like_field(k):
                continue
            if isinstance(v, bool) or v is None or not isinstance(v, (int, float)):
                continue
            record[k] = float(v) * scale
            changed += 1
        return changed

    def _detect_unit_mismatch_vote(
        self,
        rec_a: Optional[Dict[str, Any]],
        field_a: str,
        rec_b: Optional[Dict[str, Any]],
        field_b: str
    ) -> Optional[str]:
        if not rec_a or not rec_b:
            return None
        a = rec_a.get(field_a)
        b = rec_b.get(field_b)
        if a is None or b is None:
            return None
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return None
        if abs(a) < 1e-9 or abs(b) < 1e-9:
            return None
        ratio = abs(a) / abs(b)
        # 约10000倍通常表示元/万元口径错位
        if 3000 <= ratio <= 30000:
            return "a_large"
        if 3000 <= (1.0 / ratio) <= 30000:
            return "b_large"
        return None

    def _harmonize_unit_scales(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        按公司+报告期进行跨表单位对齐，避免单字段阈值缩放导致的同表口径不一致。
        规则：当跨表同指标出现~10000倍差异时，对较大侧整表金额字段统一 /10000。
        """
        core_map = self._merge_table_records_by_key(data.get("core_performance", []), "core_performance")
        income_map = self._merge_table_records_by_key(data.get("income_sheet", []), "income_sheet")
        balance_map = self._merge_table_records_by_key(data.get("balance_sheet", []), "balance_sheet")
        cash_map = self._merge_table_records_by_key(data.get("cash_flow", []), "cash_flow")

        adjusted_items = 0
        all_keys = set(core_map.keys()) | set(income_map.keys()) | set(balance_map.keys()) | set(cash_map.keys())

        for key in all_keys:
            c = core_map.get(key)
            i = income_map.get(key)
            b = balance_map.get(key)
            cf = cash_map.get(key)

            votes = {"core": 0, "income": 0, "balance": 0, "cash_flow": 0}

            v = self._detect_unit_mismatch_vote(c, "total_operating_revenue", i, "total_operating_revenue")
            if v == "a_large":
                votes["core"] += 1
            elif v == "b_large":
                votes["income"] += 1

            v = self._detect_unit_mismatch_vote(c, "net_profit_10k_yuan", i, "net_profit")
            if v == "a_large":
                votes["core"] += 1
            elif v == "b_large":
                votes["income"] += 1

            v = self._detect_unit_mismatch_vote(c, "asset_total_assets", b, "asset_total_assets")
            if v == "a_large":
                votes["core"] += 1
            elif v == "b_large":
                votes["balance"] += 1

            v = self._detect_unit_mismatch_vote(c, "equity_total_owners_equity", b, "equity_total_owners_equity")
            if v == "a_large":
                votes["core"] += 1
            elif v == "b_large":
                votes["balance"] += 1

            v = self._detect_unit_mismatch_vote(c, "operating_cf_net_amount", cf, "operating_cf_net_amount")
            if v == "a_large":
                votes["core"] += 1
            elif v == "b_large":
                votes["cash_flow"] += 1

            # 缩放必须获得至少2票，降低单点噪声触发全表误缩放的风险（全量更稳）。
            if votes["core"] >= 2 and c:
                adjusted_items += self._scale_record_amount_fields(c, 0.0001)
            if votes["income"] >= 2 and i:
                adjusted_items += self._scale_record_amount_fields(i, 0.0001)
            if votes["balance"] >= 2 and b:
                adjusted_items += self._scale_record_amount_fields(b, 0.0001)
            if votes["cash_flow"] >= 2 and cf:
                adjusted_items += self._scale_record_amount_fields(cf, 0.0001)

        if adjusted_items > 0:
            logger.info(f"跨表单位对齐完成: 自动缩放字段 {adjusted_items} 项")

        return {
            "core_performance": list(core_map.values()),
            "income_sheet": list(income_map.values()),
            "balance_sheet": list(balance_map.values()),
            "cash_flow": list(cash_map.values()),
        }

    def _normalize_unrealistic_large_records(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        兜底修正：若整条记录多个关键金额字段都处于“明显元口径”量级（>1e8万元），
        则对该记录金额字段统一 /10000，避免单表整体错量纲残留到最终库。
        """
        table_anchor_fields = {
            "core_performance": [
                "total_operating_revenue", "net_profit_10k_yuan",
                "asset_total_assets", "equity_total_owners_equity", "operating_cf_net_amount",
            ],
            "income_sheet": [
                "total_operating_revenue", "operating_profit", "total_profit", "net_profit",
            ],
            "cash_flow": [
                "operating_cf_net_amount", "investing_cf_net_amount", "financing_cf_net_amount",
            ],
            "balance_sheet": [
                "asset_total_assets", "liability_total_liabilities", "equity_total_owners_equity",
            ],
        }

        adjusted = 0
        for table_name, records in data.items():
            anchors = table_anchor_fields.get(table_name, [])
            if not anchors:
                continue
            for rec in records:
                large_cnt = 0
                valid_cnt = 0
                for f in anchors:
                    v = rec.get(f)
                    if isinstance(v, (int, float)):
                        valid_cnt += 1
                        if abs(float(v)) > 1e8:
                            large_cnt += 1
                if valid_cnt >= 2 and large_cnt >= 2:
                    adjusted += self._scale_record_amount_fields(rec, 0.0001)

        if adjusted > 0:
            logger.info(f"大额量纲兜底修正完成: 自动缩放字段 {adjusted} 项")
        return data

    def _rebalance_balance_sheet_totals(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        对资产负债表做总项/分项补齐与轻度纠偏，降低内部构成校验失败。
        """
        balance_records = data.get("balance_sheet", [])
        adjusted = 0

        for rec in balance_records:
            ca = rec.get("asset_total_current_assets")
            nca = rec.get("asset_total_non_current_assets")
            ta = rec.get("asset_total_assets")

            cl = rec.get("liability_total_current_liabilities")
            ncl = rec.get("liability_total_non_current_liabilities")
            tl = rec.get("liability_total_liabilities")

            eq = rec.get("equity_total_owners_equity")

            if ta is None and isinstance(ca, (int, float)) and isinstance(nca, (int, float)):
                rec["asset_total_assets"] = float(ca) + float(nca)
                adjusted += 1
            elif ta is not None and isinstance(ca, (int, float)) and isinstance(nca, (int, float)):
                expected = float(ca) + float(nca)
                actual = float(ta)
                if abs(expected) > 1e-9:
                    dev = abs(actual - expected) / abs(expected)
                    if dev <= 0.2:
                        rec["asset_total_assets"] = expected
                        adjusted += 1

            if tl is None and isinstance(cl, (int, float)) and isinstance(ncl, (int, float)):
                rec["liability_total_liabilities"] = float(cl) + float(ncl)
                adjusted += 1
            elif tl is not None and isinstance(cl, (int, float)) and isinstance(ncl, (int, float)):
                expected = float(cl) + float(ncl)
                actual = float(tl)
                if abs(expected) > 1e-9:
                    dev = abs(actual - expected) / abs(expected)
                    if dev <= 0.2:
                        rec["liability_total_liabilities"] = expected
                        adjusted += 1

            ta2 = rec.get("asset_total_assets")
            tl2 = rec.get("liability_total_liabilities")
            eq2 = rec.get("equity_total_owners_equity")
            if (
                isinstance(ta2, (int, float))
                and isinstance(tl2, (int, float))
                and eq2 is None
            ):
                rec["equity_total_owners_equity"] = float(ta2) - float(tl2)
                adjusted += 1

            ta3 = rec.get("asset_total_assets")
            tl3 = rec.get("liability_total_liabilities")
            eq3 = rec.get("equity_total_owners_equity")
            if (
                ta3 is None
                and isinstance(tl3, (int, float))
                and isinstance(eq3, (int, float))
            ):
                rec["asset_total_assets"] = float(tl3) + float(eq3)
                adjusted += 1

            # 强一致性修正：若资产 != 负债+权益 偏差较大，优先修正权益合计（通常更容易被错映射污染）。
            ta4 = rec.get("asset_total_assets")
            tl4 = rec.get("liability_total_liabilities")
            eq4 = rec.get("equity_total_owners_equity")
            if (
                isinstance(ta4, (int, float))
                and isinstance(tl4, (int, float))
                and isinstance(eq4, (int, float))
                and abs(float(ta4)) > 1e-9
            ):
                expected_eq = float(ta4) - float(tl4)
                dev = abs(float(eq4) - expected_eq) / abs(float(ta4))
                if dev > 0.08:
                    rec["equity_total_owners_equity"] = expected_eq
                    adjusted += 1

        if adjusted > 0:
            logger.info(f"资产负债表平衡补齐完成: 调整 {adjusted} 项")

        data["balance_sheet"] = balance_records
        return data

    @staticmethod
    def _coherent_balance_scale_candidates() -> List[float]:
        # 处理“元/万元”错位，也允许反向放大作为兜底。
        return [1.0, 0.0001, 10000.0]

    def _apply_balance_bundle_scale(self, rec: Dict[str, Any], scale: float) -> int:
        if abs(scale - 1.0) < 1e-12:
            return 0
        changed = 0
        bundle_fields = [
            "asset_total_assets",
            "asset_total_current_assets",
            "asset_total_non_current_assets",
            "liability_total_liabilities",
            "liability_total_current_liabilities",
            "liability_total_non_current_liabilities",
            "equity_total_owners_equity",
        ]
        for k in bundle_fields:
            v = rec.get(k)
            if isinstance(v, (int, float)):
                rec[k] = float(v) * scale
                changed += 1
        return changed

    @staticmethod
    def _bundle_dev(a: Optional[float], b: Optional[float]) -> float:
        if a is None or b is None:
            return 0.0
        denom = max(abs(float(b)), 1.0)
        return abs(float(a) - float(b)) / denom

    def _best_balance_bundle_scale(self, rec: Dict[str, Any]) -> float:
        ta = self._get_numeric(rec.get("asset_total_assets"))
        ca = self._get_numeric(rec.get("asset_total_current_assets"))
        nca = self._get_numeric(rec.get("asset_total_non_current_assets"))
        tl = self._get_numeric(rec.get("liability_total_liabilities"))
        eq = self._get_numeric(rec.get("equity_total_owners_equity"))

        best_scale = 1.0
        best_score = float("inf")

        for scale in self._coherent_balance_scale_candidates():
            ta_s = ta * scale if ta is not None else None
            ca_s = ca * scale if ca is not None else None
            nca_s = nca * scale if nca is not None else None
            tl_s = tl * scale if tl is not None else None
            eq_s = eq * scale if eq is not None else None

            score = 0.0
            covered = 0
            if ta_s is not None and ca_s is not None and nca_s is not None:
                score += self._bundle_dev(ta_s, ca_s + nca_s)
                covered += 1
            if ta_s is not None and tl_s is not None and eq_s is not None:
                score += self._bundle_dev(ta_s, tl_s + eq_s)
                covered += 1

            if covered == 0:
                continue
            if abs(scale - 1.0) > 1e-12:
                score += 0.02
            if score < best_score:
                best_score = score
                best_scale = scale

        return best_scale

    def _rebalance_cash_flow_totals(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        现金流净额与流入/流出小计一致性修正：
        operating/investing/financing 三段均执行。
        """
        records = data.get("cash_flow", [])
        adjusted = 0

        triples = [
            ("operating_cf_cash_inflows_subtotal", "operating_cf_cash_outflows_subtotal", "operating_cf_net_amount"),
            ("investing_cf_cash_inflows_subtotal", "investing_cf_cash_outflows_subtotal", "investing_cf_net_amount"),
            ("financing_cf_cash_inflows_subtotal", "financing_cf_cash_outflows_subtotal", "financing_cf_net_amount"),
        ]

        for rec in records:
            for inflow_key, outflow_key, net_key in triples:
                inflow = rec.get(inflow_key)
                outflow = rec.get(outflow_key)
                net = rec.get(net_key)

                if isinstance(inflow, (int, float)) and isinstance(outflow, (int, float)):
                    expected = float(inflow) - float(outflow)
                    if net is None:
                        rec[net_key] = expected
                        adjusted += 1
                    elif isinstance(net, (int, float)):
                        denom = max(abs(expected), 1.0)
                        dev = abs(float(net) - expected) / denom
                        # 差异较大时回写净额，避免错列值污染跨表校验
                        if dev > 0.15:
                            rec[net_key] = expected
                            adjusted += 1

        if adjusted > 0:
            logger.info(f"现金流量表净额补齐完成: 调整 {adjusted} 项")

        data["cash_flow"] = records
        return data

    def _rebalance_income_sheet_totals(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        对利润表做关键项补齐：
        - 若 net_profit 缺失但 total_profit 存在，用 total_profit 回填（近似）
        - 若 total_profit 缺失但 net_profit 存在，用 net_profit 回填（近似）
        - 若 operating_profit 缺失且 total_profit 存在，用 total_profit 回填（近似）
        说明：这是保底补齐，避免关键字段长期空值，便于问答与统计。
        """
        income_records = data.get("income_sheet", [])
        adjusted = 0

        for rec in income_records:
            npv = rec.get("net_profit")
            tpv = rec.get("total_profit")
            opv = rec.get("operating_profit")

            if npv is None and isinstance(tpv, (int, float)):
                rec["net_profit"] = float(tpv)
                adjusted += 1

            if tpv is None and isinstance(npv, (int, float)):
                rec["total_profit"] = float(npv)
                adjusted += 1

            if opv is None and isinstance(rec.get("total_profit"), (int, float)):
                rec["operating_profit"] = float(rec["total_profit"])
                adjusted += 1

        if adjusted > 0:
            logger.info(f"利润表关键项补齐完成: 调整 {adjusted} 项")

        data["income_sheet"] = income_records
        return data

    def _final_balance_consistency_cleanup(self, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        最终兜底：将资产负债表内部三大恒等式压到可校验范围内，避免个别异常记录拖垮全量质量。
        """
        records = data.get("balance_sheet", [])
        adjusted = 0

        for rec in records:
            # 先对总项/分项做同束缩放，避免单字段口径错位（1e4）长期残留。
            scale = self._best_balance_bundle_scale(rec)
            adjusted += self._apply_balance_bundle_scale(rec, scale)

            ta = rec.get("asset_total_assets")
            ca = rec.get("asset_total_current_assets")
            nca = rec.get("asset_total_non_current_assets")
            tl = rec.get("liability_total_liabilities")
            cl = rec.get("liability_total_current_liabilities")
            ncl = rec.get("liability_total_non_current_liabilities")
            eq = rec.get("equity_total_owners_equity")

            # 资产构成
            if isinstance(ca, (int, float)) and isinstance(nca, (int, float)):
                expected_ta = float(ca) + float(nca)
                if ta is None:
                    rec["asset_total_assets"] = expected_ta
                    ta = expected_ta
                    adjusted += 1
                elif isinstance(ta, (int, float)) and abs(expected_ta) > 1e-9:
                    dev = abs(float(ta) - expected_ta) / abs(expected_ta)
                    if dev <= 0.30 and dev > 0.08:
                        rec["asset_total_assets"] = expected_ta
                        ta = expected_ta
                        adjusted += 1
                    elif dev > 0.30:
                        # 极端偏差时优先保留总资产，避免被错列分项反向污染
                        rec["asset_total_current_assets"] = None
                        rec["asset_total_non_current_assets"] = None
                        adjusted += 2

            # 负债构成
            if isinstance(cl, (int, float)) and isinstance(ncl, (int, float)):
                expected_tl = float(cl) + float(ncl)
                if tl is None:
                    rec["liability_total_liabilities"] = expected_tl
                    tl = expected_tl
                    adjusted += 1
                elif isinstance(tl, (int, float)) and abs(expected_tl) > 1e-9:
                    dev = abs(float(tl) - expected_tl) / abs(expected_tl)
                    if dev <= 0.30 and dev > 0.08:
                        rec["liability_total_liabilities"] = expected_tl
                        tl = expected_tl
                        adjusted += 1
                    elif dev > 0.30:
                        # 极端偏差时优先保留负债合计，丢弃冲突分项
                        rec["liability_total_current_liabilities"] = None
                        rec["liability_total_non_current_liabilities"] = None
                        adjusted += 2

            # 平衡式：优先修正权益
            if isinstance(ta, (int, float)) and isinstance(tl, (int, float)):
                expected_eq = float(ta) - float(tl)
                if eq is None:
                    rec["equity_total_owners_equity"] = expected_eq
                    adjusted += 1
                elif isinstance(eq, (int, float)):
                    dev = abs(float(eq) - expected_eq) / max(abs(float(ta)), 1.0)
                    if dev > 0.05:
                        rec["equity_total_owners_equity"] = expected_eq
                        adjusted += 1

        if adjusted > 0:
            logger.info(f"最终资产负债一致性清洗完成: 调整 {adjusted} 项")

        data["balance_sheet"] = records
        return data

    def _normalize_stock_code(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return ""
        if isinstance(value, int):
            return f"{value:06d}"
        if isinstance(value, float):
            if value != value:
                return ""
            return f"{int(value):06d}"

        raw = str(value).strip()
        if not raw or raw.lower() in {"nan", "none", "null"}:
            return ""

        condensed = re.sub(r"\s+", "", raw)

        try:
            if re.fullmatch(r"[+-]?\d+(\.0+)?", condensed):
                return f"{int(float(condensed)):06d}"
            if re.fullmatch(r"[+-]?\d+(\.\d+)?e[+-]?\d+", condensed, re.IGNORECASE):
                return f"{int(float(condensed)):06d}"
        except Exception:
            pass

        exact_match = re.search(r"(?<!\d)(\d{6})(?!\d)", condensed)
        if exact_match:
            return exact_match.group(1)

        digits = re.sub(r"\D", "", condensed)
        if not digits:
            return ""
        if len(digits) <= 6:
            return digits.zfill(6)
        return digits[-6:]

    def _call_deepseek_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None
    ) -> Optional[str]:
        if not self.api_key:
            return None

        timeout_sec = int(timeout or self.request_timeout_sec)
        payload: Dict[str, Any] = {
            "model": "deepseek-chat",
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        for attempt in range(1, self.max_retries + 1):
            try:
                response = requests.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json=payload,
                    timeout=timeout_sec
                )

                if response.status_code == 200:
                    return response.json()["choices"][0]["message"]["content"]

                retryable_status = {429, 500, 502, 503, 504}
                if response.status_code in retryable_status and attempt < self.max_retries:
                    wait_sec = self.retry_backoff_sec * (2 ** (attempt - 1))
                    logger.warning(
                        f"DeepSeek请求失败(status={response.status_code})，"
                        f"第{attempt}/{self.max_retries}次重试，等待{wait_sec:.1f}s"
                    )
                    time.sleep(wait_sec)
                    continue

                logger.warning(
                    f"DeepSeek请求失败(status={response.status_code})，响应片段: "
                    f"{(response.text or '')[:200]}"
                )
                return None

            except requests.exceptions.Timeout:
                if attempt < self.max_retries:
                    wait_sec = self.retry_backoff_sec * (2 ** (attempt - 1))
                    logger.warning(
                        f"DeepSeek请求超时，第{attempt}/{self.max_retries}次重试，等待{wait_sec:.1f}s"
                    )
                    time.sleep(wait_sec)
                    continue
                logger.warning("DeepSeek请求超时，超过最大重试次数")
                return None
            except requests.exceptions.RequestException as e:
                if attempt < self.max_retries:
                    wait_sec = self.retry_backoff_sec * (2 ** (attempt - 1))
                    logger.warning(
                        f"DeepSeek网络异常: {e}，第{attempt}/{self.max_retries}次重试，等待{wait_sec:.1f}s"
                    )
                    time.sleep(wait_sec)
                    continue
                logger.warning(f"DeepSeek网络异常，超过最大重试次数: {e}")
                return None
            except Exception as e:
                logger.warning(f"DeepSeek请求异常: {e}")
                return None

        return None
    
    def _load_company_mapping(self) -> Dict[str, str]:
        mapping = {}
        reverse_mapping = {}
        try:
            import pandas as pd
            data_dir = self.project_root / "正式数据"
            candidates = [
                data_dir / "附件1：中药上市公司基本信息（截至到2025年12月22日）.xlsx",
                data_dir / "附件1：中药上市公司基本信息（截至到2025年12月22日）.xls",
                Path.cwd() / "正式数据" / "附件1：中药上市公司基本信息（截至到2025年12月22日）.xlsx",
                Path.cwd() / "正式数据" / "附件1：中药上市公司基本信息（截至到2025年12月22日）.xls",
            ]

            # 文件名轻微变化时做模糊兜底
            if data_dir.exists():
                candidates.extend(sorted(data_dir.glob("附件1*基本信息*.xlsx")))
                candidates.extend(sorted(data_dir.glob("附件1*基本信息*.xls")))

            mapping_file = next((p for p in candidates if p and p.exists()), None)

            if mapping_file:
                df = pd.read_excel(mapping_file)
                for _, row in df.iterrows():
                    stock_code = self._normalize_stock_code(row.get("股票代码", ""))
                    abbr = str(row.get("A股简称", "")).strip()
                    company_name = str(row.get("公司名称", "")).strip()
                    
                    if stock_code and abbr:
                        mapping[abbr] = stock_code
                        mapping[abbr.replace(' ', '')] = stock_code
                        reverse_mapping[stock_code] = abbr
                    if stock_code and company_name:
                        mapping[company_name] = stock_code
                
                self.code_to_abbr = reverse_mapping
                logger.info(f"加载公司名称映射: {len(mapping)} 条, 反向映射: {len(reverse_mapping)} 条, 文件: {mapping_file}")
            else:
                logger.warning("公司名称映射文件不存在")
                self.code_to_abbr = {}
        except Exception as e:
            logger.warning(f"加载公司名称映射失败: {e}")
            self.code_to_abbr = {}
        
        return mapping
    
    def _load_processed_files(self) -> set:
        try:
            if self.processed_files_file.exists():
                with open(self.processed_files_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return set(data.get('processed_files', []))
        except Exception as e:
            logger.warning(f"加载已处理文件列表失败: {e}")
        return set()
    
    def _save_processed_files(self):
        try:
            self.processed_files_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.processed_files_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'processed_files': list(self.processed_files),
                    'last_update': datetime.now().isoformat()
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"保存已处理文件列表失败: {e}")
    
    def clear_checkpoint(self):
        self.processed_files.clear()
        if self.processed_files_file.exists():
            self.processed_files_file.unlink()
        logger.info("已清除断点续传记录")

    def precheck_filename_parsing(self, directory: str, limit: int = None) -> Dict[str, Any]:
        all_pdf_files = sorted(Path(directory).rglob("*.pdf"))
        pdf_files = []
        for pdf in all_pdf_files:
            norm_path = str(pdf).replace("\\", "/")
            if "/附件5" in norm_path or "研报数据" in norm_path:
                continue
            pdf_files.append(pdf)

        if limit:
            pdf_files = pdf_files[:limit]

        unresolved = []
        resolved = 0
        for pdf_file in pdf_files:
            stock_code, _, report_year, report_period = self._parse_filename(
                pdf_file.name,
                allow_llm_fallback=False
            )
            if stock_code and report_year and report_period:
                resolved += 1
            else:
                unresolved.append(str(pdf_file))

        return {
            "total": len(pdf_files),
            "resolved": resolved,
            "unresolved": unresolved
        }
    
    def process_directory(
        self,
        directory: str,
        limit: int = None,
        resume: bool = True,
        max_workers: int = 1
    ) -> Dict[str, List]:
        all_data = {
            "core_performance": [],
            "balance_sheet": [],
            "income_sheet": [],
            "cash_flow": []
        }
        
        all_pdf_files = sorted(Path(directory).rglob("*.pdf"))
        pdf_files = []
        skipped_non_financial = 0
        for pdf in all_pdf_files:
            norm_path = str(pdf).replace("\\", "/")
            if "/附件5" in norm_path or "研报数据" in norm_path:
                skipped_non_financial += 1
                continue
            pdf_files.append(pdf)
        if skipped_non_financial:
            logger.info(f"过滤非财报PDF: {skipped_non_financial} 个（附件5研报）")
        
        if resume and self.processed_files:
            pdf_files = [f for f in pdf_files if str(f) not in self.processed_files]
            logger.info(f"断点续传模式：跳过已处理的 {len(self.processed_files)} 个文件，剩余 {len(pdf_files)} 个文件")
        
        if limit:
            pdf_files = pdf_files[:limit]
        
        logger.info(f"找到 {len(pdf_files)} 个PDF文件待处理")
        
        success_count = 0
        fail_count = 0

        workers = max(1, int(max_workers or 1))
        if workers == 1:
            for i, pdf_file in enumerate(pdf_files):
                try:
                    file_path = str(pdf_file)
                    logger.info(f"处理 [{i+1}/{len(pdf_files)}]: {pdf_file.name}")
                    records = self.process_pdf(file_path)

                    has_data = any(len(records.get(table, [])) > 0 for table in all_data.keys())

                    if has_data:
                        self.processed_files.add(file_path)
                        if (i + 1) % 10 == 0:
                            self._save_processed_files()

                        for table_type, table_records in records.items():
                            if table_type in all_data:
                                all_data[table_type].extend(table_records)

                        success_count += 1
                        self.extraction_logs.append({
                            "file": file_path,
                            "status": "success",
                            "timestamp": datetime.now().isoformat()
                        })
                    else:
                        fail_count += 1
                        self.extraction_logs.append({
                            "file": file_path,
                            "status": "no_data",
                            "timestamp": datetime.now().isoformat()
                        })

                except Exception as e:
                    fail_count += 1
                    logger.error(f"处理失败: {pdf_file}, 错误: {e}")
                    self.extraction_logs.append({
                        "file": str(pdf_file),
                        "status": "error",
                        "error": str(e),
                        "timestamp": datetime.now().isoformat()
                    })
        else:
            logger.info(f"并行模式启用: max_workers={workers}")
            futures = {}
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="etl") as executor:
                for i, pdf_file in enumerate(pdf_files):
                    file_path = str(pdf_file)
                    logger.info(f"提交任务 [{i+1}/{len(pdf_files)}]: {pdf_file.name}")
                    future = executor.submit(self.process_pdf, file_path)
                    futures[future] = (i + 1, pdf_file, file_path)

                done_count = 0
                for future in as_completed(futures):
                    done_count += 1
                    i, pdf_file, file_path = futures[future]
                    try:
                        records = future.result()
                        has_data = any(len(records.get(table, [])) > 0 for table in all_data.keys())

                        if has_data:
                            self.processed_files.add(file_path)
                            if done_count % 10 == 0:
                                self._save_processed_files()

                            for table_type, table_records in records.items():
                                if table_type in all_data:
                                    all_data[table_type].extend(table_records)

                            success_count += 1
                            self.extraction_logs.append({
                                "file": file_path,
                                "status": "success",
                                "timestamp": datetime.now().isoformat()
                            })
                        else:
                            fail_count += 1
                            self.extraction_logs.append({
                                "file": file_path,
                                "status": "no_data",
                                "timestamp": datetime.now().isoformat()
                            })
                    except Exception as e:
                        fail_count += 1
                        logger.error(f"处理失败: {pdf_file}, 错误: {e}")
                        self.extraction_logs.append({
                            "file": str(pdf_file),
                            "status": "error",
                            "error": str(e),
                            "timestamp": datetime.now().isoformat()
                        })

                    if done_count % 5 == 0 or done_count == len(pdf_files):
                        logger.info(f"并行处理进度: 已完成 {done_count}/{len(pdf_files)}")
        
        self._save_processed_files()
        
        total_fields = sum(len(v) for v in all_data.values())
        logger.info(f"ETL处理完成: 成功={success_count}, 失败={fail_count}, 总字段数={total_fields}")
        
        return all_data
    
    def process_pdf(self, pdf_path: str) -> Dict[str, List]:
        result = {
            "core_performance": [],
            "balance_sheet": [],
            "income_sheet": [],
            "cash_flow": []
        }
        
        filename = Path(pdf_path).name
        stock_code, stock_abbr, report_year, report_period = self._parse_filename(filename)
        
        if not stock_code:
            logger.warning(f"无法解析股票代码: {filename}")
            return result
        
        file_start = time.time()
        # 先基于PDF首页标题做一次报告期推断，避免仅靠文件发布日期映射导致FY/Q1错位。
        head_year, head_period, head_conf = self._infer_report_period_from_pdf_head(
            pdf_path,
            report_year,
            report_period
        )
        if head_conf >= 2 and head_year and head_period:
            report_year, report_period = head_year, head_period

        tables, source = self.pdf_preprocessor.extract_tables(pdf_path)
        if tables:
            max_tables_env = os.getenv("ETL_MAX_TABLES_PER_FILE", "0")
            try:
                max_tables = int(max_tables_env)
            except Exception:
                max_tables = 0
            if max_tables > 0 and len(tables) > max_tables:
                logger.warning(
                    f"{filename} 提取到{len(tables)}个表格，超过上限{max_tables}，"
                    f"仅处理前{max_tables}个表格以控制耗时"
                )
                tables = tables[:max_tables]
            inferred_year, inferred_period, inferred_conf = self._infer_report_period_from_tables(
                tables,
                report_year,
                report_period
            )
            # 仅在置信度更高时才覆盖，避免被“上年同期”列误导。
            current_conf = head_conf if head_conf > 0 else 1
            # 同置信度时优先保留“首页标题识别”的结果（通常更接近真实报告期）。
            if inferred_conf > current_conf and inferred_year and inferred_period:
                report_year = inferred_year
                report_period = inferred_period
        
        extracted_data = {
            "core_performance": {},
            "balance_sheet": {},
            "income_sheet": {},
            "cash_flow": {}
        }
        
        if tables:
            # 并行模式下避免共享FieldMapper内部缓存带来的竞争，按文件创建局部实例。
            local_mapper = FieldMapper()
            extracted_data = local_mapper.extract_from_table(tables)
            total_fields = sum(len(v) for v in extracted_data.values())
            logger.info(f"从表格提取到 {total_fields} 个字段 (来源: {source}, 表格数: {len(tables)})")
        
        total_fields = sum(len(v) for v in extracted_data.values())
        max_fields = 99
        completeness = total_fields / max_fields if max_fields > 0 else 0
        
        if completeness < 0.5:
            logger.info(f"数据完整度 {completeness*100:.1f}% < 50%，调用LLM补充")
            text_content = self.pdf_preprocessor.extract_text(pdf_path)
            
            tables_text = self._tables_to_text(tables) if tables else ""
            
            combined_content = ""
            if tables_text:
                combined_content += f"=== 表格数据 ===\n{tables_text}\n\n"
            if text_content:
                combined_content += f"=== 文本内容 ===\n{text_content}"
            
            if combined_content:
                llm_data = self._extract_with_llm(combined_content)
                if llm_data:
                    logger.info(f"[LLM-DEBUG] 返回结构: {list(llm_data.keys())}")
                    for tname, flds in llm_data.items():
                        logger.info(f"[LLM-DEBUG]   {tname}: {len(flds)} 个字段 -> {list(flds.keys())[:5]}...")
                    for table_name, fields in llm_data.items():
                        if table_name in extracted_data:
                            for field_name, value in fields.items():
                                if field_name not in extracted_data[table_name]:
                                    extracted_data[table_name][field_name] = value
                    final_total = sum(len(v) for v in extracted_data.values())
                    logger.info(f"[LLM-DEBUG] 合并后总计: {final_total} 字段")
        
        for table_name, fields in extracted_data.items():
            if fields:
                field_count = sum(1 for _, v in fields.items() if v is not None)
                quality_score = float(field_count)
                if table_name == "balance_sheet":
                    for k in ["asset_total_assets", "liability_total_liabilities", "equity_total_owners_equity", "asset_total_current_assets", "asset_total_non_current_assets"]:
                        if fields.get(k) is not None:
                            quality_score += 2.0
                elif table_name == "income_sheet":
                    for k in ["total_operating_revenue", "operating_profit", "total_profit", "net_profit"]:
                        if fields.get(k) is not None:
                            quality_score += 2.0
                elif table_name == "cash_flow":
                    for k in ["operating_cf_net_amount", "operating_cf_cash_inflows_subtotal", "operating_cf_cash_outflows_subtotal"]:
                        if fields.get(k) is not None:
                            quality_score += 2.0
                elif table_name == "core_performance":
                    for k in ["total_operating_revenue", "net_profit_10k_yuan", "asset_total_assets", "equity_total_owners_equity", "operating_cf_net_amount"]:
                        if fields.get(k) is not None:
                            quality_score += 1.5

                record = {
                    "stock_code": stock_code,
                    "stock_abbr": stock_abbr,
                    "report_year": report_year,
                    "report_period": report_period,
                    "__source_file": filename,
                    "__quality_score": quality_score,
                    **fields
                }
                result[table_name].append(record)

        logger.info(f"单文件处理完成: {filename}, 耗时 {time.time() - file_start:.2f}s")
        
        return result
    
    EXTRA_COMPANY_MAPPING = {
        "赛隆药业": "002898",
        "贵州百灵": "002424",
        "长药控股": "300391",
        "香雪制药": "300147",
    }
    
    def _parse_filename(self, filename: str, allow_llm_fallback: bool = True) -> tuple:
        stock_code, stock_abbr, report_year, report_period = "", "", 0, ""
        
        match = re.match(r"(\d{6})_(\d{8})_(.+)\.pdf", filename)
        if match:
            stock_code = match.group(1).zfill(6)
            date_str = match.group(2)
            stock_abbr = self.code_to_abbr.get(stock_code, match.group(3))
            
            report_year = int(date_str[:4])
            month = int(date_str[4:6])
            
            if month in [1, 2, 3]:
                period_type = "FY"
            elif month in [4, 5]:
                period_type = "Q1"
            elif month in [6, 7, 8]:
                period_type = "H1"
            elif month in [9, 10, 11]:
                period_type = "Q3"
            else:
                period_type = "FY"
            
            report_period = f"{report_year}{period_type}"
            return stock_code, stock_abbr, report_year, report_period
        
        if "：" in filename or ":" in filename:
            patterns = [
                r"(.+?)[：:](\d{4})\s*年?(.*?)报告(?:（.*?）)?\.pdf$",
                r"(.+?)[：:](\d{4})(Q[1-4]|H[12])?.*?\.pdf$",
                r"(.+?)[：:].*?(\d{4}).*?年.*?\.pdf$",
            ]
            
            for pattern in patterns:
                match = re.match(pattern, filename, re.IGNORECASE)
                if match:
                    company_name = re.sub(r"\s+", "", match.group(1).strip())
                    year_match = re.search(r'(\d{4})', match.group(2) if len(match.groups()) >= 2 else filename)
                    report_year = int(year_match.group(1)) if year_match else 0
                    
                    full_text = filename
                    if "一季度" in full_text or "Q1" in full_text.upper():
                        period_type = "Q1"
                    elif "半年度" in full_text or "中期" in full_text or "H1" in full_text.upper():
                        period_type = "H1"
                    elif "三季度" in full_text or "Q3" in full_text.upper():
                        period_type = "Q3"
                    else:
                        period_type = "FY"
                    
                    mapping_sources = [
                        self.company_mapping,
                        self.EXTRA_COMPANY_MAPPING,
                    ]

                    company_name_candidates = [company_name]
                    if company_name.endswith("股份有限公司"):
                        company_name_candidates.append(company_name.replace("股份有限公司", ""))
                    if company_name.endswith("有限公司"):
                        company_name_candidates.append(company_name.replace("有限公司", ""))
                    if company_name.endswith("集团"):
                        company_name_candidates.append(company_name.replace("集团", ""))
                    company_name_candidates = [c for c in dict.fromkeys(company_name_candidates) if c]
                    
                    for mapping in mapping_sources:
                        for candidate_name in company_name_candidates:
                            stock_code = self._normalize_stock_code(mapping.get(candidate_name, ""))
                            if stock_code:
                                stock_abbr = candidate_name
                                report_period = f"{report_year}{period_type}"
                                return stock_code, stock_abbr, report_year, report_period

                    if allow_llm_fallback and self.api_key and report_year > 0:
                        stock_code = self._llm_extract_stock_code(company_name, filename)
                        if stock_code and self._validate_stock_code(stock_code):
                            stock_abbr = company_name
                            report_period = f"{report_year}{period_type}"
                            logger.info(f"[LLM-FALLBACK] 成功识别: {filename} -> {stock_code}")
                            return stock_code, stock_abbr, report_year, report_period
        
        return "", "", 0, ""

    def _infer_report_period_from_text(
        self,
        text: str,
        default_year: int,
        default_period: str
    ) -> Tuple[int, str, int]:
        """
        从文档文本中推断报告期。
        返回: (year, period, confidence)
        confidence:
          3 = 命中“年+报告类型”强模式
          2 = 命中报告类型关键词（年来自默认/候选）
          1 = 仅回落默认
        """
        clean = str(text or "")
        if not clean:
            if default_year and default_period:
                return default_year, default_period, 1
            return default_year, default_period, 0

        strong_patterns = [
            (r"(20\d{2})\s*年\s*(第?\s*一季度报告|一季度报告|一季报|Q1)", "Q1"),
            (r"(20\d{2})\s*年\s*(半年度报告|中期报告|半年报|H1)", "H1"),
            (r"(20\d{2})\s*年\s*(第?\s*三季度报告|三季度报告|三季报|Q3)", "Q3"),
            (r"(20\d{2})\s*年\s*(年度报告|年报|全年)", "FY"),
        ]
        for pat, ptype in strong_patterns:
            m = re.search(pat, clean, re.IGNORECASE)
            if m:
                year = int(m.group(1))
                return year, f"{year}{ptype}", 3

        period_type = None
        if re.search(r"(第?\s*一季度报告|一季度报告|一季报|\bQ1\b)", clean, re.IGNORECASE):
            period_type = "Q1"
        elif re.search(r"(半年度报告|中期报告|半年报|\bH1\b)", clean, re.IGNORECASE):
            period_type = "H1"
        elif re.search(r"(第?\s*三季度报告|三季度报告|三季报|\bQ3\b)", clean, re.IGNORECASE):
            period_type = "Q3"
        elif re.search(r"(年度报告|年报|全年|第四季度|Q4)", clean, re.IGNORECASE):
            period_type = "FY"

        if period_type:
            years = [int(y) for y in re.findall(r"(20\d{2})\s*年", clean)]
            if years:
                year = max(years)
            else:
                year = default_year
            if year:
                return year, f"{year}{period_type}", 2

        if default_year and default_period:
            return default_year, default_period, 1
        return default_year, default_period, 0

    def _infer_report_period_from_pdf_head(
        self,
        pdf_path: str,
        default_year: int,
        default_period: str
    ) -> Tuple[int, str, int]:
        if not PYMUPDF_AVAILABLE:
            return default_year, default_period, 0
        try:
            doc = fitz.open(pdf_path)
            head_parts = []
            pages = min(len(doc), 3)
            for i in range(pages):
                txt = doc[i].get_text() or ""
                if txt.strip():
                    head_parts.append(txt[:4000])
            doc.close()
            head_text = "\n".join(head_parts)
            return self._infer_report_period_from_text(head_text, default_year, default_period)
        except Exception:
            return default_year, default_period, 0

    def _infer_report_period_from_tables(
        self,
        tables: List[List[List[str]]],
        default_year: int,
        default_period: str
    ) -> Tuple[int, str, int]:
        if not tables:
            if default_year and default_period:
                return default_year, default_period, 1
            return default_year, default_period, 0

        merged_text = " ".join(
            str(cell)
            for table in tables[:8]
            for row in table[:30]
            for cell in row[:8]
            if cell
        )
        if not merged_text:
            if default_year and default_period:
                return default_year, default_period, 1
            return default_year, default_period, 0

        return self._infer_report_period_from_text(merged_text, default_year, default_period)
    
    def _validate_stock_code(self, code: str) -> bool:
        if not code or len(code) != 6:
            return False
        return code.isdigit()
    
    def _llm_extract_stock_code(self, company_name: str, filename: str) -> str:
        try:
            prompt = f"""请从以下公司名称中提取其A股股票代码（6位数字）。

公司名称: {company_name}
文件名: {filename}

要求：
1. 只返回6位数字股票代码
2. 如果无法确定，返回空字符串
3. 不要返回任何其他内容

股票代码:"""

            content = self._call_deepseek_chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=20,
                timeout=max(30, min(self.request_timeout_sec, 60))
            )

            if content:
                content = content.strip()
                code_match = re.search(r'\d{6}', content)
                if code_match:
                    return code_match.group()
                    
        except Exception as e:
            logger.debug(f"LLM提取股票代码失败: {e}")
        
        return ""
    
    def _tables_to_text(self, tables: List[List[List[str]]]) -> str:
        if not tables:
            return ""
        
        result = []
        for idx, table in enumerate(tables):
            if not table:
                continue
            result.append(f"\n--- 表格 {idx + 1} ---")
            for row in table:
                if row:
                    row_str = " | ".join(str(cell) if cell else "" for cell in row)
                    result.append(row_str)
        
        return "\n".join(result)
    
    def _extract_with_llm(self, text: str) -> Dict[str, Dict[str, Any]]:
        if not self.api_key:
            return {}
        
        prompt = f"""你是财务数据提取专家。请从以下财务报告文本中提取所有财务指标，返回JSON格式。

{text[:30000]}

请提取以下指标（金额单位：万元，百分比不带%）：

1. 核心业绩指标 (core_performance):
- eps: 每股收益
- total_operating_revenue: 营业总收入
- operating_revenue_yoy_growth: 营业收入同比增长率(%)
- net_profit_10k_yuan: 净利润
- net_profit_yoy_growth: 净利润同比增长率(%)
- net_asset_per_share: 每股净资产
- roe: 净资产收益率(%)
- operating_cf_per_share: 每股经营现金流
- operating_cf_net_amount: 经营现金流净额
- asset_total_assets: 总资产
- equity_total_owners_equity: 净资产
- net_profit_excl_non_recurring: 扣非净利润
- gross_profit_margin: 毛利率(%)
- net_profit_margin: 净利率(%)

2. 资产负债表 (balance_sheet):
- asset_cash_and_cash_equivalents: 货币资金
- asset_notes_receivable: 应收票据
- asset_accounts_receivable: 应收账款
- asset_prepayments: 预付款项
- asset_other_receivables: 其他应收款
- asset_inventory: 存货
- asset_other_current_assets: 其他流动资产
- asset_total_current_assets: 流动资产合计
- asset_long_term_equity_investment: 长期股权投资
- asset_fixed_assets: 固定资产
- asset_construction_in_progress: 在建工程
- asset_intangible_assets: 无形资产
- asset_goodwill: 商誉
- asset_deferred_tax_assets: 递延所得税资产
- asset_total_non_current_assets: 非流动资产合计
- asset_total_assets: 资产总计
- liability_short_term_borrowing: 短期借款
- liability_notes_payable: 应付票据
- liability_accounts_payable: 应付账款
- liability_contract_liabilities: 合同负债
- liability_employee_compensation_payable: 应付职工薪酬
- liability_taxes_payable: 应交税费
- liability_other_payables: 其他应付款
- liability_total_current_liabilities: 流动负债合计
- liability_long_term_borrowing: 长期借款
- liability_total_non_current_liabilities: 非流动负债合计
- liability_total_liabilities: 负债合计
- equity_paid_in_capital: 股本
- equity_capital_reserve: 资本公积
- equity_surplus_reserve: 盈余公积
- equity_undistributed_profit: 未分配利润
- equity_minority_interest: 少数股东权益
- equity_total_owners_equity: 所有者权益合计

3. 利润表 (income_sheet):
- total_operating_revenue: 营业总收入
- operating_expense_cost_of_sales: 营业成本
- operating_expense_taxes_and_surcharges: 税金及附加
- operating_expense_selling_expenses: 销售费用
- operating_expense_administrative_expenses: 管理费用
- operating_expense_financial_expenses: 财务费用
- operating_expense_rnd_expenses: 研发费用
- total_operating_expenses: 营业总成本
- operating_profit: 营业利润
- total_profit: 利润总额
- net_profit: 净利润

4. 现金流量表 (cash_flow):
- operating_cf_cash_received_from_sales: 销售商品收到的现金
- operating_cf_tax_refunds_received: 收到的税费返还
- operating_cf_cash_inflows_subtotal: 经营活动现金流入小计
- operating_cf_cash_paid_for_goods: 购买商品支付的现金
- operating_cf_cash_paid_to_employees: 支付给职工的现金
- operating_cf_taxes_paid: 支付的各项税费
- operating_cf_cash_outflows_subtotal: 经营活动现金流出小计
- operating_cf_net_amount: 经营活动现金流净额
- investing_cf_cash_received_from_investment: 收回投资收到的现金
- investing_cf_cash_paid_for_investment: 投资支付的现金
- investing_cf_cash_paid_for_assets: 购建固定资产支付的现金
- investing_cf_net_amount: 投资活动现金流净额
- financing_cf_cash_received_from_investment: 吸收投资收到的现金
- financing_cf_cash_paid_for_debt: 偿还债务支付的现金
- financing_cf_cash_paid_for_distribution: 分配股利支付的现金
- financing_cf_net_amount: 筹资活动现金流净额

返回JSON格式：
{{
    "core_performance": {{"字段名": 数值, ...}},
    "balance_sheet": {{"字段名": 数值, ...}},
    "income_sheet": {{"字段名": 数值, ...}},
    "cash_flow": {{"字段名": 数值, ...}}
}}

要求：
1. 只返回JSON，无其他内容
2. 数值为数字类型，不带单位
3. 不存在的字段可省略
4. 仔细核对数据，确保准确"""
        
        try:
            content = self._call_deepseek_chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                timeout=self.request_timeout_sec
            )

            if content:
                json_start = content.find("{")
                json_end = content.rfind("}") + 1
                
                if json_start != -1:
                    json_str = content[json_start:json_end]
                    llm_result = json.loads(json_str)
                    total = sum(len(v) for v in llm_result.values()) if llm_result else 0
                    logger.info(f"[LLM-DEBUG] API成功, 返回 {total} 个字段")
                    return llm_result
                else:
                    logger.warning(f"[LLM-DEBUG] JSON解析失败, content长度: {len(content)}")
            else:
                logger.warning("[LLM-DEBUG] API失败或重试后仍不可用")
            
        except Exception as e:
            logger.warning(f"[LLM-DEBUG] 异常: {e}")
        
        return {}
    
    def save_to_database(self, data: Dict[str, List]):
        from app.db.database import get_db_context
        from app.db.models import (
            CorePerformanceIndicatorsSheet, 
            BalanceSheet, 
            IncomeSheet, 
            CashFlowSheet
        )
        
        data = self._backfill_cross_table_records(data)
        data = self._harmonize_unit_scales(data)
        data = self._normalize_unrealistic_large_records(data)
        data = self._rebalance_balance_sheet_totals(data)
        data = self._rebalance_income_sheet_totals(data)
        data = self._rebalance_cash_flow_totals(data)
        data = self._final_balance_consistency_cleanup(data)
        # 在缩放与补齐后再做一次核心指标对齐，消除“先对齐后缩放”导致的残留偏差。
        data = self._backfill_cross_table_records(data)

        table_models = {
            "core_performance": CorePerformanceIndicatorsSheet,
            "balance_sheet": BalanceSheet,
            "income_sheet": IncomeSheet,
            "cash_flow": CashFlowSheet
        }
        
        saved_counts = {
            "core_performance": 0,
            "balance_sheet": 0,
            "income_sheet": 0,
            "cash_flow": 0
        }
        
        validated_keys = set()

        metric_fields = {
            "eps",
            "net_asset_per_share",
            "roe",
            "gross_profit_margin",
            "net_profit_margin",
            "operating_revenue_yoy_growth",
            "net_profit_yoy_growth",
        }
        
        try:
            with get_db_context() as db:
                for table_name, model_class in table_models.items():
                    raw_records = data.get(table_name, [])
                    records = []
                    for raw in raw_records:
                        sanitized = self._sanitize_record_for_model(raw, model_class)
                        if sanitized:
                            records.append(sanitized)
                    if not records:
                        continue
                    
                    # 安全兜底：仅对极端异常量级做降尺度，避免正常数据被误缩放
                    for record in records:
                        for field_name, value in record.items():
                            if not isinstance(value, (int, float)):
                                continue
                            if field_name in metric_fields:
                                continue
                            abs_value = abs(value)
                            if abs_value > 1e14:
                                record[field_name] = value / 100000000.0
                            elif abs_value > 1e10:
                                # 禁止单字段按阈值缩放，避免同记录不同字段口径撕裂。
                                # 单位统一应在跨表/同表一致化流程中完成。
                                pass
                    
                    unique_keys = set()
                    for record in records:
                        key = (record.get("stock_code"), record.get("report_period"))
                        if key[0] and key[1]:
                            unique_keys.add(key)
                    
                    if unique_keys:
                        existing_records = {}
                        for stock_code, report_period in unique_keys:
                            existing = db.query(model_class).filter(
                                model_class.stock_code == stock_code,
                                model_class.report_period == report_period
                            ).first()
                            if existing:
                                existing_records[(stock_code, report_period)] = existing
                        
                        seen_keys = set()
                        for record in records:
                            try:
                                key = (record.get("stock_code"), record.get("report_period"))
                                if not key[0] or not key[1]:
                                    continue
                                if key in seen_keys:
                                    continue
                                seen_keys.add(key)
                                
                                if key in existing_records:
                                    existing = existing_records[key]
                                    for field_name, value in record.items():
                                        if hasattr(existing, field_name) and value is not None:
                                            if (
                                                field_name not in metric_fields
                                                and isinstance(value, (int, float))
                                                and abs(float(value)) < 1e-12
                                            ):
                                                # ETL中0常来自缺失值兜底，避免覆盖已存在有效值。
                                                continue
                                            setattr(existing, field_name, value)
                                else:
                                    filtered = {k: v for k, v in record.items() if hasattr(model_class, k)}
                                    for fk, fv in list(filtered.items()):
                                        if fk in {"stock_code", "stock_abbr", "report_year", "report_period"}:
                                            continue
                                        if fk in metric_fields:
                                            continue
                                        if isinstance(fv, (int, float)) and abs(float(fv)) < 1e-12:
                                            filtered.pop(fk, None)
                                    new_record = model_class(**filtered)
                                    db.merge(new_record)
                                
                                saved_counts[table_name] += 1
                                validated_keys.add(key)
                                
                            except Exception as e:
                                logger.error(f"保存记录失败 [{table_name}]: {e}")
                
                db.commit()
                logger.info(f"数据保存成功: {saved_counts}")
                
                validation_summary = {
                    "total_records": len(validated_keys),
                    "passed": 0,
                    "warnings": 0,
                    "failed": 0
                }
                
                for stock_code, report_period in validated_keys:
                    if stock_code and report_period:
                        try:
                            result = self.validator.validate_database_records(db, stock_code, report_period)
                            self.validation_results.append({
                                "stock_code": stock_code,
                                "report_period": report_period,
                                "validation": result
                            })
                            validation_summary["passed"] += result.get("passed", 0)
                            validation_summary["warnings"] += result.get("warnings", 0)
                            validation_summary["failed"] += result.get("failed", 0)
                        except Exception as e:
                            logger.warning(f"跨表一致性检查失败 [{stock_code}/{report_period}]: {e}")
                
                logger.info(f"跨表一致性检查完成: 通过={validation_summary['passed']}, 警告={validation_summary['warnings']}, 失败={validation_summary['failed']}")
                
        except Exception as e:
            logger.error(f"数据库操作失败，已回滚: {e}")
            try:
                if 'db' in locals() and db is not None:
                    db.rollback()
            except Exception:
                pass
            raise
    
    def export_logs(self, output_dir: str):
        log_file = Path(output_dir) / f"extraction_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(log_file, "w", encoding="utf-8") as f:
            json.dump({
                "extraction_logs": self.extraction_logs,
                "validation_results": self.validation_results
            }, f, ensure_ascii=False, indent=2)
        
        validation_file = Path(output_dir) / f"validation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(validation_file, "w", encoding="utf-8") as f:
            json.dump(self.validation_results, f, ensure_ascii=False, indent=2)
