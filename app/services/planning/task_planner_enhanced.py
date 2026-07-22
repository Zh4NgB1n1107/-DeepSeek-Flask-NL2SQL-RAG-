from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from enum import Enum
from loguru import logger


class TaskType(Enum):
    DATABASE_QUERY = "database_query"
    RAG_SEARCH = "rag_search"
    CALCULATE = "calculate"
    COMPARE = "compare"
    RANK = "rank"
    SUMMARIZE = "summarize"
    VALIDATE = "validate"


@dataclass
class Task:
    id: str
    type: TaskType
    description: str
    deps: List[str] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)
    priority: int = 1
    result: Any = None
    status: str = "pending"


@dataclass 
class DAG:
    tasks: Dict[str, Task] = field(default_factory=dict)
    edges: List[tuple] = field(default_factory=list)
    
    def add_task(self, task: Task):
        self.tasks[task.id] = task
    
    def add_edge(self, from_id: str, to_id: str):
        self.edges.append((from_id, to_id))
    
    def get_execution_order(self) -> List[str]:
        visited = set()
        order = []
        
        def visit(task_id):
            if task_id in visited:
                return
            visited.add(task_id)
            
            for from_id, to_id in self.edges:
                if to_id == task_id and from_id not in visited:
                    visit(from_id)
            
            order.append(task_id)
        
        for task_id in self.tasks:
            if task_id not in visited:
                visit(task_id)
        
        return order
    
    def validate(self) -> bool:
        order = self.get_execution_order()
        executed = set()
        
        for task_id in order:
            task = self.tasks[task_id]
            for dep_id in task.deps:
                if dep_id not in executed:
                    logger.error(f"DAG验证失败: 任务{task_id}依赖{dep_id}但未在执行顺序中")
                    return False
            executed.add(task_id)
        
        return True


class TaskPlannerEnhanced:
    
    def __init__(self):
        self.patterns = {
            "ranking": {
                "keywords": ["Top", "top", "排名", "前", "最大", "最高", "最低", "最少"],
                "template": self._plan_ranking_query
            },
            "comparison": {
                "keywords": ["对比", "差异", "比较", "vs", "和", "与", "谁更"],
                "template": self._plan_comparison_query
            },
            "trend": {
                "keywords": ["趋势", "变化", "增长", "下降", "同比", "环比"],
                "template": self._plan_trend_analysis
            },
            "complex_multi_step": {
                "keywords": ["哪些", "多少", "如何", "为什么", "分析"],
                "template": self._plan_complex_query
            }
        }
    
    def plan_tasks(self, query: str, intent: str, companies: List[str] = None, indicators: List[str] = None, time_range: Dict = None) -> DAG:
        dag = DAG()
        
        query_lower = query.lower()
        
        for pattern_name, pattern_config in self.patterns.items():
            keywords = pattern_config["keywords"]
            if any(kw.lower() in query_lower for kw in keywords):
                template_func = pattern_config["template"]
                template_func(dag, query, companies, indicators, time_range)
                break
        else:
            self._plan_simple_query(dag, query, companies, indicators, time_range)
        
        if not dag.tasks:
            self._plan_fallback(dag, query)
        
        if dag.validate():
            logger.info(f"任务规划完成: {len(dag.tasks)}个任务, 执行顺序={dag.get_execution_order()}")
        else:
            logger.warning("DAG验证失败，使用简化计划")
            return self._plan_fallback(DAG(), query)
        
        return dag
    
    def _plan_ranking_query(self, dag: DAG, query, companies, indicators, time_range):
        n = self._extract_top_n(query)
        indicator = indicators[0] if indicators else "total_operating_revenue"
        
        dag.add_task(Task(
            id="query_all_data",
            type=TaskType.DATABASE_QUERY,
            description=f"查询所有公司{indicator}数据",
            deps=[],
            params={"companies": companies or [], "indicators": [indicator], "time_range": time_range}
        ))
        
        dag.add_task(Task(
            id="calculate_metrics",
            type=TaskType.CALCULATE,
            description=f"计算{indicator}相关指标(同比增长率等)",
            deps=["query_all_data"]
        ))
        
        dag.add_task(Task(
            id="rank_results",
            type=TaskType.RANK,
            description=f"按{indicator}排序取Top{n}",
            deps=["calculate_metrics"],
            params={"top_n": n}
        ))
        
        dag.add_task(Task(
            id="summarize",
            type=TaskType.SUMMARIZE,
            description=f"汇总Top{n}结果并生成结论",
            deps=["rank_results"]
        ))
        
        dag.add_edge("query_all_data", "calculate_metrics")
        dag.add_edge("calculate_metrics", "rank_results")
        dag.add_edge("rank_results", "summarize")
    
    def _plan_comparison_query(self, dag: DAG, query, companies, indicators, time_range):
        if len(companies) >= 2:
            for i, company in enumerate(companies[:2]):
                dag.add_task(Task(
                    id=f"query_company_{i+1}",
                    type=TaskType.DATABASE_QUERY,
                    description=f"查询{company}的数据",
                    params={"companies": [company], "indicators": indicators, "time_range": time_range}
                ))
            
            dag.add_task(Task(
                id="compare_results",
                type=TaskType.COMPARE,
                description=f"对比{'、'.join(companies[:2])}的数据差异",
                deps=[f"query_company_{i+1}" for i in range(min(len(companies), 2))]
            ))
            
            dag.add_task(Task(
                id="generate_insights",
                type=TaskType.SUMMARIZE,
                description="生成对比洞察和结论",
                deps=["compare_results"]
            ))
            
            for i in range(min(len(companies), 2)):
                dag.add_edge(f"query_company_{i+1}", "compare_results")
            dag.add_edge("compare_results", "generate_insights")
    
    def _plan_trend_analysis(self, dag: DAG, query, companies, indicators, time_range):
        company = companies[0] if companies else None
        indicator = indicators[0] if indicators else "total_operating_revenue"
        
        dag.add_task(Task(
            id="query_time_series",
            type=TaskType.DATABASE_QUERY,
            description=f"查询{company or '各公司'}{indicator}时间序列数据",
            params={"companies": companies or [], "indicators": [indicator], "time_range": time_range}
        ))
        
        dag.add_task(Task(
            id="calculate_trends",
            type=TaskType.CALCULATE,
            description="计算同比增长率和环比变化",
            deps=["query_time_series"]
        ))
        
        dag.add_task(Task(
            id="detect_patterns",
            type=TaskType.VALIDATE,
            description="识别趋势拐点和异常值",
            deps=["calculate_trends"]
        ))
        
        dag.add_task(Task(
            id="visualize_trend",
            type=TaskType.SUMMARIZE,
            description="生成趋势图表和分析报告",
            deps=["detect_patterns"]
        ))
        
        dag.add_edge("query_time_series", "calculate_trends")
        dag.add_edge("calculate_trends", "detect_patterns")
        dag.add_edge("detect_patterns", "visualize_trend")
    
    def _plan_complex_query(self, dag: DAG, query, companies, indicators, time_range):
        has_rag = any(kw in query.lower() for kw in ['研报', '报告', '行业', '政策', '推荐', '评级'])
        
        if has_rag:
            dag.add_task(Task(
                id="db_query",
                type=TaskType.DATABASE_QUERY,
                description="查询结构化数据库",
                deps=[]
            ))
            
            dag.add_task(Task(
                id="rag_search",
                type=TaskType.RAG_SEARCH,
                description="检索研报知识库补充信息",
                deps=[]
            ))
            
            dag.add_task(Task(
                id="cross_validate",
                type=TaskType.VALIDATE,
                description="交叉验证数据库与研报一致性",
                deps=["db_query", "rag_search"]
            ))
            
            dag.add_task(Task(
                id="synthesize_answer",
                type=TaskType.SUMMARIZE,
                description="综合数据库和研报信息生成最终答案",
                deps=["cross_validate"]
            ))
            
            dag.add_edge("db_query", "cross_validate")
            dag.add_edge("rag_search", "cross_validate")
            dag.add_edge("cross_validate", "synthesize_answer")
        else:
            self._plan_simple_query(dag, query, companies, indicators, time_range)
    
    def _plan_simple_query(self, dag: DAG, query, companies, indicators, time_range):
        dag.add_task(Task(
            id="single_query",
            type=TaskType.DATABASE_QUERY,
            description=f"执行简单查询: {query[:50]}...",
            params={"companies": companies, "indicators": indicators, "time_range": time_range}
        ))
        
        dag.add_task(Task(
            id="format_result",
            type=TaskType.SUMMARIZE,
            description="格式化查询结果",
            deps=["single_query"]
        ))
        
        dag.add_edge("single_query", "format_result")
    
    def _plan_fallback(self, dag: DAG, query):
        dag.add_task(Task(
            id="fallback_query",
            type=TaskType.DATABASE_QUERY,
            description=f"执行查询(兜底): {query[:50]}"
        ))
        return dag
    
    def _extract_top_n(self, query: str) -> int:
        import re
        match = re.search(r'Top\s*(\d+)|前\s*(\d+)|(\d+)\s*家', query, re.IGNORECASE)
        if match:
            for group in match.groups():
                if group:
                    return int(group)
        return 10
    
    def explain_plan(self, dag: DAG) -> str:
        order = dag.get_execution_order()
        lines = ["📋 任务执行计划:", ""]
        
        for i, task_id in enumerate(order, 1):
            task = dag.tasks[task_id]
            deps_str = f" (依赖: {', '.join(task.deps)})" if task.deps else ""
            lines.append(f"  Step {i}: [{task.type.value}] {task.description}{deps_str}")
        
        return "\n".join(lines)
