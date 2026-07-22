from dataclasses import dataclass
from typing import List, Optional
import re
from loguru import logger


@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str]
    warnings: List[str]
    sanitized_sql: Optional[str] = None


class SQLValidator:
    def __init__(self):
        self.dangerous_patterns = [
            r";\s*DROP",
            r";\s*DELETE",
            r";\s*TRUNCATE",
            r";\s*UPDATE",
            r";\s*INSERT",
            r"--",
            r"/\*",
            r"\*/",
            r"UNION\s+SELECT",
            r"INTO\s+OUTFILE",
            r"LOAD_FILE",
        ]
        
        self.allowed_tables = [
            "core_performance_indicators_sheet",
            "balance_sheet",
            "income_sheet",
            "cash_flow_sheet",
            "company_basic_info",
        ]
    
    def validate(self, sql: str, params: dict = None) -> ValidationResult:
        errors = []
        warnings = []
        
        sql_upper = sql.upper()
        for pattern in self.dangerous_patterns:
            if re.search(pattern, sql_upper, re.IGNORECASE):
                errors.append(f"检测到危险SQL模式: {pattern}")
        
        if not sql.strip().upper().startswith("SELECT"):
            errors.append("只允许SELECT查询")
        
        table_found = False
        for table in self.allowed_tables:
            if table in sql:
                table_found = True
                break
        
        if not table_found:
            warnings.append("未识别到允许的表名")
        
        sanitized_sql = sql
        sanitized_sql = re.sub(r';.*$', '', sanitized_sql, flags=re.MULTILINE)
        
        is_valid = len(errors) == 0
        
        return ValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            sanitized_sql=sanitized_sql if is_valid else None
        )
