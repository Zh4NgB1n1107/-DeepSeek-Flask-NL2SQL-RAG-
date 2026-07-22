import os
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
matplotlib.rcParams['axes.unicode_minus'] = False

from loguru import logger


class ChartType(Enum):
    LINE = "折线图"
    BAR = "柱状图"
    PIE = "饼图"
    TABLE = "表格"
    NONE = "无"


@dataclass
class ChartResult:
    chart_type: ChartType
    file_path: Optional[str]
    title: str
    description: str
    success: bool
    error_message: Optional[str] = None


class ChartGenerator:
    def __init__(self, output_dir: str = "result"):
        output_path = Path(output_dir)
        self.output_dir = output_path if output_path.name == "web_charts" else output_path / "web_charts"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        self.color_palette = [
            '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728',
            '#9467bd', '#8c564b', '#e377c2', '#7f7f7f',
            '#bcbd22', '#17becf'
        ]
    
    def determine_chart_type(self, data: List[Dict], query_type: str) -> ChartType:
        if not data:
            return ChartType.NONE
        
        if query_type == "trend_analysis":
            return ChartType.LINE
        elif query_type in ["ranking_stat", "comparison"]:
            return ChartType.BAR
        elif len(data) > 10:
            return ChartType.TABLE
        else:
            return ChartType.BAR
    
    def generate(
        self,
        data: List[Dict],
        chart_type: ChartType,
        title: str,
        x_field: str = None,
        y_fields: List[str] = None,
        label_field: str = None,
        question_id: str = "Q",
        sequence: int = 1
    ) -> ChartResult:
        if not data:
            return ChartResult(
                chart_type=ChartType.NONE,
                file_path=None,
                title=title,
                description="无数据",
                success=False,
                error_message="数据为空"
            )
        
        try:
            if chart_type == ChartType.LINE:
                return self._generate_line_chart(data, title, x_field, y_fields, question_id, sequence)
            elif chart_type == ChartType.BAR:
                return self._generate_bar_chart(data, title, x_field, y_fields, label_field, question_id, sequence)
            elif chart_type == ChartType.PIE:
                return self._generate_pie_chart(data, title, y_fields[0] if y_fields else None, label_field, question_id, sequence)
            else:
                return ChartResult(
                    chart_type=ChartType.NONE,
                    file_path=None,
                    title=title,
                    description="不生成图表",
                    success=True
                )
        except Exception as e:
            logger.error(f"生成图表失败: {e}")
            return ChartResult(
                chart_type=chart_type,
                file_path=None,
                title=title,
                description="生成失败",
                success=False,
                error_message=str(e)
            )
    
    def _generate_line_chart(
        self,
        data: List[Dict],
        title: str,
        x_field: str,
        y_fields: List[str],
        question_id: str,
        sequence: int
    ) -> ChartResult:
        fig, ax = plt.subplots(figsize=(12, 6))
        
        x_key = x_field or "report_period"
        x_values = [str(d.get(x_key, d.get("report_year", i))) for i, d in enumerate(data)]
        
        for i, y_field in enumerate(y_fields or []):
            y_values = [d.get(y_field) for d in data]
            y_values = [v if v is not None else 0 for v in y_values]
            
            ax.plot(x_values, y_values, marker='o', label=y_field, 
                   color=self.color_palette[i % len(self.color_palette)])
        
        ax.set_title(title, fontsize=14, fontweight='bold')
        ax.set_xlabel(x_key or "时间", fontsize=12)
        ax.set_ylabel("数值", fontsize=12)
        if y_fields:
            ax.legend(loc='best')
        ax.grid(True, alpha=0.3)
        
        plt.xticks(rotation=45, ha='right')
        plt.tight_layout()
        
        file_path = self._get_file_path(question_id, sequence, "line")
        plt.savefig(file_path, dpi=150, bbox_inches='tight')
        plt.close()
        
        return ChartResult(
            chart_type=ChartType.LINE,
            file_path=str(file_path),
            title=title,
            description=f"折线图展示{title}的趋势变化",
            success=True
        )
    
    def _generate_bar_chart(
        self,
        data: List[Dict],
        title: str,
        x_field: str,
        y_fields: List[str],
        label_field: str,
        question_id: str,
        sequence: int
    ) -> ChartResult:
        fig, ax = plt.subplots(figsize=(12, 6))
        
        labels = [str(d.get(label_field or x_field, f"项目{i+1}")) for i, d in enumerate(data)]
        x_pos = range(len(labels))
        
        if y_fields and len(y_fields) > 0:
            y_field = y_fields[0]
            values = [d.get(y_field) if d.get(y_field) is not None else 0 for d in data]
            
            bars = ax.bar(x_pos, values, color=self.color_palette[:len(values)])
            
            for bar, val in zip(bars, values):
                if val is not None:
                    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height(),
                           f'{self._format_value(val)}', ha='center', va='bottom', fontsize=9)
        else:
            values = [1 for _ in data]
            ax.bar(x_pos, values, color=self.color_palette[:len(values)])
        
        ax.set_title(title, fontsize=14, fontweight='bold')
        ax.set_xlabel(label_field or x_field or "类别", fontsize=12)
        ax.set_ylabel("数值", fontsize=12)
        ax.set_xticks(x_pos)
        ax.set_xticklabels(labels, rotation=45, ha='right')
        
        plt.tight_layout()
        
        file_path = self._get_file_path(question_id, sequence, "bar")
        plt.savefig(file_path, dpi=150, bbox_inches='tight')
        plt.close()
        
        return ChartResult(
            chart_type=ChartType.BAR,
            file_path=str(file_path),
            title=title,
            description=f"柱状图展示{title}的对比情况",
            success=True
        )
    
    def _generate_pie_chart(
        self,
        data: List[Dict],
        title: str,
        y_field: str,
        label_field: str,
        question_id: str,
        sequence: int
    ) -> ChartResult:
        fig, ax = plt.subplots(figsize=(10, 8))
        
        labels = [str(d.get(label_field, f"项目{i+1}")) for i, d in enumerate(data)]
        values = [d.get(y_field) if d.get(y_field) is not None else 0 for d in data]
        if any(v < 0 for v in values):
            values = [abs(v) for v in values]
        if not any(values):
            raise ValueError("饼图数据全为空或为零")
        
        ax.pie(values, labels=labels, autopct='%1.1f%%', startangle=90)
        ax.set_title(title, fontsize=14, fontweight='bold')
        
        plt.tight_layout()
        
        file_path = self._get_file_path(question_id, sequence, "pie")
        plt.savefig(file_path, dpi=150, bbox_inches='tight')
        plt.close()
        
        return ChartResult(
            chart_type=ChartType.PIE,
            file_path=str(file_path),
            title=title,
            description=f"饼图展示{title}的占比分布",
            success=True
        )
    
    def _get_file_path(self, question_id: str, sequence: int, chart_type: str) -> Path:
        filename = f"{question_id}_{sequence}.jpg"
        return self.output_dir / filename
    
    def _format_value(self, value: Any) -> str:
        if value is None:
            return "N/A"
        if isinstance(value, (int, float)):
            if abs(value) >= 100000000:
                return f"{value/100000000:.2f}亿"
            elif abs(value) >= 10000:
                return f"{value/10000:.2f}万"
            else:
                return f"{value:.2f}"
        return str(value)
