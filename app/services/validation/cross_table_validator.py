import logging
from typing import Dict, List, Any, Optional, Tuple
from decimal import Decimal
from datetime import datetime

logger = logging.getLogger(__name__)


class CrossTableValidator:
    
    def __init__(self, tolerance: float = 0.01):
        self.tolerance = tolerance
        self.validation_results = []
    
    def validate_all(self, data: Dict[str, Any]) -> Dict[str, Any]:
        self.validation_results = []
        
        def normalize_table(table_data):
            if isinstance(table_data, list):
                if len(table_data) > 0:
                    return table_data[0]
                else:
                    return {}
            return table_data
        
        core = normalize_table(data.get("core_performance", {}))
        balance = normalize_table(data.get("balance_sheet", {}))
        income = normalize_table(data.get("income_sheet", {}))
        cashflow = normalize_table(data.get("cash_flow", {}))
        
        self._validate_balance_sheet(balance)
        self._validate_core_vs_income(core, income)
        self._validate_core_vs_balance(core, balance)
        self._validate_core_vs_cashflow(core, cashflow)
        
        passed = sum(1 for r in self.validation_results if r["status"] == "PASS")
        warnings = sum(1 for r in self.validation_results if r["status"] == "WARNING")
        failed = sum(1 for r in self.validation_results if r["status"] == "FAIL")
        
        return {
            "total_checks": len(self.validation_results),
            "passed": passed,
            "warnings": warnings,
            "failed": failed,
            "details": self.validation_results,
            "is_valid": failed == 0
        }
    
    def _validate_balance_sheet(self, balance: Dict[str, Any]) -> None:
        if not balance:
            return
        
        total_assets = balance.get("asset_total_assets")
        current_assets = balance.get("asset_total_current_assets")
        non_current_assets = balance.get("asset_total_non_current_assets")
        
        if all(v is not None for v in [total_assets, current_assets, non_current_assets]):
            expected = self._to_decimal(current_assets) + self._to_decimal(non_current_assets)
            actual = self._to_decimal(total_assets)
            self._add_result(
                "资产负债表-资产构成",
                expected,
                actual,
                "资产总计 = 流动资产 + 非流动资产"
            )
        
        total_liabilities = balance.get("liability_total_liabilities")
        current_liabilities = balance.get("liability_total_current_liabilities")
        non_current_liabilities = balance.get("liability_total_non_current_liabilities")
        
        if all(v is not None for v in [total_liabilities, current_liabilities, non_current_liabilities]):
            expected = self._to_decimal(current_liabilities) + self._to_decimal(non_current_liabilities)
            actual = self._to_decimal(total_liabilities)
            self._add_result(
                "资产负债表-负债构成",
                expected,
                actual,
                "负债合计 = 流动负债 + 非流动负债"
            )
        
        total_equity = balance.get("equity_total_owners_equity")
        
        if all(v is not None for v in [total_assets, total_liabilities, total_equity]):
            expected = self._to_decimal(total_liabilities) + self._to_decimal(total_equity)
            actual = self._to_decimal(total_assets)
            self._add_result(
                "资产负债表-平衡检查",
                expected,
                actual,
                "资产总计 = 负债合计 + 所有者权益"
            )
    
    def _validate_core_vs_income(self, core: Dict[str, Any], income: Dict[str, Any]) -> None:
        if not core or not income:
            return
        
        core_revenue = core.get("total_operating_revenue")
        income_revenue = income.get("total_operating_revenue")
        
        if core_revenue is not None and income_revenue is not None:
            self._add_result(
                "核心指标vs利润表-营业总收入",
                self._to_decimal(core_revenue),
                self._to_decimal(income_revenue),
                "核心业绩指标.营业总收入 = 利润表.营业总收入"
            )
        
        core_profit = core.get("net_profit_10k_yuan")
        income_profit = income.get("net_profit")
        
        if core_profit is not None and income_profit is not None:
            self._add_result(
                "核心指标vs利润表-净利润",
                self._to_decimal(core_profit),
                self._to_decimal(income_profit),
                "核心业绩指标.净利润 = 利润表.净利润"
            )
    
    def _validate_core_vs_balance(self, core: Dict[str, Any], balance: Dict[str, Any]) -> None:
        if not core or not balance:
            return
        
        core_total_assets = core.get("asset_total_assets")
        balance_total_assets = balance.get("asset_total_assets")
        
        if core_total_assets is not None and balance_total_assets is not None:
            self._add_result(
                "核心指标vs资产负债表-总资产",
                self._to_decimal(core_total_assets),
                self._to_decimal(balance_total_assets),
                "核心业绩指标.总资产 = 资产负债表.资产总计"
            )
        
        core_equity = core.get("equity_total_owners_equity")
        balance_equity = balance.get("equity_total_owners_equity")
        
        if core_equity is not None and balance_equity is not None:
            self._add_result(
                "核心指标vs资产负债表-净资产",
                self._to_decimal(core_equity),
                self._to_decimal(balance_equity),
                "核心业绩指标.净资产 = 资产负债表.所有者权益"
            )
    
    def _validate_core_vs_cashflow(self, core: Dict[str, Any], cashflow: Dict[str, Any]) -> None:
        if not core or not cashflow:
            return
        
        core_cf = core.get("operating_cf_net_amount")
        cashflow_cf = cashflow.get("operating_cf_net_amount")
        
        if core_cf is not None and cashflow_cf is not None:
            self._add_result(
                "核心指标vs现金流量表-经营现金流",
                self._to_decimal(core_cf),
                self._to_decimal(cashflow_cf),
                "核心业绩指标.经营现金流净额 = 现金流量表.经营现金流净额"
            )
    
    def _to_decimal(self, value: Any) -> Decimal:
        if value is None:
            return Decimal(0)
        if isinstance(value, Decimal):
            return value
        try:
            return Decimal(str(value))
        except:
            return Decimal(0)
    
    def _add_result(self, check_name: str, expected: Decimal, actual: Decimal, description: str) -> None:
        if expected == 0 and actual == 0:
            status = "PASS"
            diff_pct = 0
        elif expected == 0:
            status = "WARNING"
            diff_pct = 100
        else:
            diff = abs(expected - actual)
            diff_pct = float(diff / abs(expected) * 100)
            
            if diff_pct <= self.tolerance * 100:
                status = "PASS"
            elif diff_pct <= 5:
                status = "WARNING"
            else:
                status = "FAIL"
        
        result = {
            "check_name": check_name,
            "description": description,
            "expected": float(expected),
            "actual": float(actual),
            "difference_pct": round(diff_pct, 2),
            "status": status,
            "timestamp": datetime.now().isoformat()
        }
        
        self.validation_results.append(result)
        
        if status == "FAIL":
            logger.warning(f"一致性检查失败: {check_name} - 差异 {diff_pct:.2f}%")
        elif status == "WARNING":
            logger.info(f"一致性检查警告: {check_name} - 差异 {diff_pct:.2f}%")
        else:
            logger.debug(f"一致性检查通过: {check_name}")
    
    def validate_database_records(self, session, stock_code: str, report_period: str) -> Dict[str, Any]:
        from app.db.models import (
            CorePerformanceIndicatorsSheet,
            BalanceSheet,
            IncomeSheet,
            CashFlowSheet
        )
        
        core = session.query(CorePerformanceIndicatorsSheet).filter_by(
            stock_code=stock_code, report_period=report_period
        ).first()
        
        balance = session.query(BalanceSheet).filter_by(
            stock_code=stock_code, report_period=report_period
        ).first()
        
        income = session.query(IncomeSheet).filter_by(
            stock_code=stock_code, report_period=report_period
        ).first()
        
        cashflow = session.query(CashFlowSheet).filter_by(
            stock_code=stock_code, report_period=report_period
        ).first()
        
        data = {
            "core_performance": self._model_to_dict(core) if core else {},
            "balance_sheet": self._model_to_dict(balance) if balance else {},
            "income_sheet": self._model_to_dict(income) if income else {},
            "cash_flow": self._model_to_dict(cashflow) if cashflow else {}
        }
        
        return self.validate_all(data)
    
    def _model_to_dict(self, model) -> Dict[str, Any]:
        if model is None:
            return {}
        
        result = {}
        for column in model.__table__.columns:
            value = getattr(model, column.name)
            result[column.name] = value
        
        return result


def validate_cross_table_consistency(data: Dict[str, Dict[str, Any]], tolerance: float = 0.01) -> Dict[str, Any]:
    validator = CrossTableValidator(tolerance=tolerance)
    return validator.validate_all(data)


def validate_database_record(session, stock_code: str, report_period: str, tolerance: float = 0.01) -> Dict[str, Any]:
    validator = CrossTableValidator(tolerance=tolerance)
    return validator.validate_database_records(session, stock_code, report_period)
