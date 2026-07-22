import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from enum import Enum

from loguru import logger


class TaskType(Enum):
    QUERY_DB = "query_db"
    SEARCH_RAG = "search_rag"
    CALCULATE = "calculate"
    COMPARE = "compare"
    RANK = "rank"
    AGGREGATE = "aggregate"
    VISUALIZE = "visualize"
    SYNTHESIZE = "synthesize"


@dataclass
class TaskNode:
    task_id: str
    task_type: TaskType
    description: str
    params: Dict[str, Any] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)
    result: Any = None
    status: str = "pending"


@dataclass
class TaskGraph:
    nodes: List[TaskNode] = field(default_factory=list)
    execution_order: List[str] = field(default_factory=list)
    
    def add_node(self, node: TaskNode):
        self.nodes.append(node)
    
    def get_node(self, task_id: str) -> Optional[TaskNode]:
        for node in self.nodes:
            if node.task_id == task_id:
                return node
        return None
    
    def topological_sort(self) -> List[str]:
        in_degree = {node.task_id: 0 for node in self.nodes}
        
        for node in self.nodes:
            for dep in node.dependencies:
                if dep in in_degree:
                    in_degree[node.task_id] += 1
        
        queue = [tid for tid, deg in in_degree.items() if deg == 0]
        result = []
        
        while queue:
            current = queue.pop(0)
            result.append(current)
            
            for node in self.nodes:
                if current in node.dependencies:
                    in_degree[node.task_id] -= 1
                    if in_degree[node.task_id] == 0:
                        queue.append(node.task_id)
        
        self.execution_order = result
        return result


class TaskPlanner:
    def __init__(self):
        self.patterns = self._init_patterns()
        self.rag_keywords = ["研报", "报告", "政策", "医保目录", "新增产品", "原因", "为什么"]
        self.visualize_keywords = ["画图", "绘图", "可视化", "柱状图", "折线图", "饼图", "箱线图", "散点图", "直方图"]
        self.compare_keywords = ["对比", "比较", "相比", "差异", "区别"]
        self.rank_keywords = ["排名", "前十", "前五", "top", "最高", "最低"]
        self.aggregate_keywords = ["平均", "均值", "合计", "总计", "多少家", "数量"]
    
    def _init_patterns(self) -> List[Dict]:
        return [
            {
                "pattern": r"(.+)的(.+)是(多少|什么)",
                "tasks": [
                    {"type": TaskType.QUERY_DB, "description": "查询数据库获取{0}的{1}"}
                ]
            },
            {
                "pattern": r"(.+)排名(前|top)(\d+)",
                "tasks": [
                    {"type": TaskType.RANK, "description": "按{0}排名前{2}"},
                    {"type": TaskType.QUERY_DB, "description": "获取排名结果详情"}
                ]
            },
            {
                "pattern": r"(.+)同比(增长|变化)",
                "tasks": [
                    {"type": TaskType.QUERY_DB, "description": "查询{0}历史数据"},
                    {"type": TaskType.CALCULATE, "description": "计算同比增长率"}
                ]
            },
            {
                "pattern": r"(.+)和(.+)相比",
                "tasks": [
                    {"type": TaskType.QUERY_DB, "description": "查询{0}数据"},
                    {"type": TaskType.QUERY_DB, "description": "查询{1}数据"},
                    {"type": TaskType.COMPARE, "description": "比较两者差异"}
                ]
            },
            {
                "pattern": r"研报|报告|分析",
                "tasks": [
                    {"type": TaskType.SEARCH_RAG, "description": "检索研报知识库"}
                ]
            }
        ]
    
    def plan(self, query: str) -> TaskGraph:
        graph = TaskGraph()
        
        sub_queries = self._split_complex_query(query)
        
        if len(sub_queries) > 1:
            dependency_chain = []
            for i, sub_query in enumerate(sub_queries):
                task_type = self._infer_task_type(sub_query)
                node = TaskNode(
                    task_id=f"sub_{i}",
                    task_type=task_type,
                    description=sub_query,
                    params={"query": sub_query, "source_query": query},
                    dependencies=dependency_chain[-1:] if task_type == TaskType.VISUALIZE else []
                )
                graph.add_node(node)
                dependency_chain.append(node.task_id)

            graph.add_node(TaskNode(
                task_id="synthesize",
                task_type=TaskType.SYNTHESIZE,
                description="综合多意图子任务结果",
                params={"query": query},
                dependencies=dependency_chain
            ))
        else:
            graph = self._plan_single(query)
        
        graph.topological_sort()
        
        logger.info(f"任务规划完成: {len(graph.nodes)} 个任务节点")
        return graph
    
    def _split_complex_query(self, query: str) -> List[str]:
        normalized = query.replace("；", "。").replace(";", "。")
        normalized = re.sub(r"[①②③④]", "。", normalized)
        normalized = re.sub(r"(首先|然后|接着|最后|并且|同时|以及|再|并同步|并用)", "。", normalized)

        parts = [part.strip(" ，。？?") for part in re.split(r"[。？！!?]", normalized) if part.strip(" ，。？?")]
        if len(parts) <= 1:
            return [query]

        meaningful_parts = []
        for part in parts:
            if len(part) < 4:
                continue
            if any(keyword in part for keyword in self.visualize_keywords + self.compare_keywords + self.rank_keywords + self.aggregate_keywords):
                meaningful_parts.append(part)
                continue
            if re.search(r"(查询|分析|列出|展示|统计|对比|比较|筛选|绘制|生成)", part):
                meaningful_parts.append(part)

        return meaningful_parts or [query]

    def _infer_task_type(self, query: str) -> TaskType:
        if any(keyword in query for keyword in self.rag_keywords):
            return TaskType.SEARCH_RAG
        if any(keyword in query for keyword in self.visualize_keywords):
            return TaskType.VISUALIZE
        if any(keyword in query for keyword in self.compare_keywords):
            return TaskType.COMPARE
        if any(keyword in query.lower() for keyword in self.rank_keywords):
            return TaskType.RANK
        if any(keyword in query for keyword in self.aggregate_keywords):
            return TaskType.AGGREGATE
        return TaskType.QUERY_DB
    
    def _plan_single(self, query: str, prefix: str = "") -> TaskGraph:
        graph = TaskGraph()
        
        matched = False
        for pattern_info in self.patterns:
            match = re.search(pattern_info["pattern"], query)
            if match:
                matched = True
                for i, task_info in enumerate(pattern_info["tasks"]):
                    description = task_info["description"]
                    if match.groups():
                        for j, group in enumerate(match.groups()):
                            if group:
                                description = description.replace(f"{{{j}}}", group)
                    
                    node = TaskNode(
                        task_id=f"{prefix}task_{i}",
                        task_type=task_info["type"],
                        description=description,
                        params={"query": query}
                    )
                    if i > 0:
                        node.dependencies.append(f"{prefix}task_{i-1}")
                    
                    graph.add_node(node)
                break
        
        if not matched:
            node = TaskNode(
                task_id=f"{prefix}task_0",
                task_type=self._infer_task_type(query),
                description=f"处理查询: {query}",
                params={"query": query}
            )
            graph.add_node(node)
        
        return graph
    
    def plan_b2001(self) -> TaskGraph:
        graph = TaskGraph()
        
        graph.add_node(TaskNode(
            task_id="get_top10_profit",
            task_type=TaskType.RANK,
            description="获取2024年利润最高的Top10企业",
            params={"year": 2024, "indicator": "profit", "top_n": 10}
        ))
        
        graph.add_node(TaskNode(
            task_id="get_yoy_data",
            task_type=TaskType.QUERY_DB,
            description="获取这些企业的利润和销售额同比数据",
            params={},
            dependencies=["get_top10_profit"]
        ))
        
        graph.add_node(TaskNode(
            task_id="calculate_changes",
            task_type=TaskType.CALCULATE,
            description="计算同比增长率",
            params={},
            dependencies=["get_yoy_data"]
        ))
        
        graph.add_node(TaskNode(
            task_id="synthesize_result",
            task_type=TaskType.SYNTHESIZE,
            description="汇总结论",
            params={},
            dependencies=["calculate_changes"]
        ))
        
        graph.topological_sort()
        return graph
