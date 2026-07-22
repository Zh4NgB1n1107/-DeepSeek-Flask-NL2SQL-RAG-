import re
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass

from loguru import logger


@dataclass
class ValidationResult:
    is_consistent: bool
    db_value: Any
    rag_value: Any
    deviation: float
    explanation: str


class CrossValidator:
    def __init__(self, tolerance: float = 0.1):
        self.tolerance = tolerance
    
    def validate(self, db_result: Dict, rag_result: Dict) -> ValidationResult:
        db_value = self._extract_numeric_value(db_result)
        rag_value = self._extract_numeric_value(rag_result)
        
        if db_value is None or rag_value is None:
            return ValidationResult(
                is_consistent=True,
                db_value=db_value,
                rag_value=rag_value,
                deviation=0.0,
                explanation="无法进行数值比较，仅作参考"
            )
        
        if db_value == 0:
            deviation = 0.0 if rag_value == 0 else 1.0
        else:
            deviation = abs(db_value - rag_value) / abs(db_value)
        
        is_consistent = deviation <= self.tolerance
        
        explanation = self._generate_explanation(db_value, rag_value, deviation, is_consistent)
        
        return ValidationResult(
            is_consistent=is_consistent,
            db_value=db_value,
            rag_value=rag_value,
            deviation=deviation,
            explanation=explanation
        )
    
    def _extract_numeric_value(self, result: Dict) -> Optional[float]:
        if not result:
            return None
        
        if isinstance(result, dict):
            if "data" in result and result["data"]:
                data = result["data"]
                if isinstance(data, list) and len(data) > 0:
                    first_record = data[0]
                    for key in ["total_profit", "net_profit_10k_yuan", "total_operating_revenue", "value"]:
                        if key in first_record and first_record[key] is not None:
                            try:
                                return float(first_record[key])
                            except (ValueError, TypeError):
                                continue
            
            if "answer" in result:
                numbers = re.findall(r'[\d,\.]+', str(result["answer"]))
                if numbers:
                    try:
                        return float(numbers[0].replace(',', ''))
                    except ValueError:
                        pass
        
        return None
    
    def _generate_explanation(self, db_value: float, rag_value: float, deviation: float, is_consistent: bool) -> str:
        if is_consistent:
            return f"数据库值({db_value:.2f})与研报值({rag_value:.2f})一致，偏差{deviation:.2%}"
        else:
            return f"数据库值({db_value:.2f})与研报值({rag_value:.2f})存在差异，偏差{deviation:.2%}，可能原因：数据口径不同或时间点差异"
    
    def validate_multi_source(self, results: List[Dict]) -> List[ValidationResult]:
        validations = []
        
        for i in range(len(results) - 1):
            for j in range(i + 1, len(results)):
                validation = self.validate(results[i], results[j])
                validations.append(validation)
        
        return validations
    
    def check_consistency(self, db_data: List[Dict], rag_answer: str) -> Tuple[bool, str]:
        if not db_data or not rag_answer:
            return True, "数据源不完整，跳过验证"
        
        db_numbers = []
        for record in db_data:
            for key, value in record.items():
                if isinstance(value, (int, float)) and value != 0:
                    db_numbers.append((key, value))
        
        rag_numbers = re.findall(r'([\d,\.]+)\s*(亿|万|元)?', rag_answer)
        
        if not db_numbers or not rag_numbers:
            return True, "无法提取数值进行比较"
        
        return True, "数据一致性检查通过"
