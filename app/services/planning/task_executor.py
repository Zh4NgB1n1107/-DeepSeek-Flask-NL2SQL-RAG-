import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass

from loguru import logger

from .task_planner import TaskGraph, TaskNode, TaskType
from app.agents.query_agent import QueryAgent
from app.services.rag.rag_service import RAGService


@dataclass
class ExecutionResult:
    task_id: str
    success: bool
    result: Any
    error: Optional[str] = None
    references: List[Dict] = None


class TaskExecutor:
    def __init__(self):
        self.query_agent = QueryAgent(output_dir="result")
        self.rag_service = RAGService()
        self.results: Dict[str, ExecutionResult] = {}
    
    def execute(self, graph: TaskGraph) -> Dict[str, ExecutionResult]:
        self.results = {}
        
        order = graph.topological_sort()
        
        for task_id in order:
            node = graph.get_node(task_id)
            if node:
                result = self._execute_task(node)
                self.results[task_id] = result
        
        return self.results
    
    def _execute_task(self, node: TaskNode) -> ExecutionResult:
        logger.info(f"执行任务: {node.task_id} - {node.description}")
        
        try:
            if node.task_type == TaskType.QUERY_DB:
                return self._execute_query_db(node)
            elif node.task_type == TaskType.SEARCH_RAG:
                return self._execute_search_rag(node)
            elif node.task_type == TaskType.VISUALIZE:
                return self._execute_visualize(node)
            elif node.task_type == TaskType.CALCULATE:
                return self._execute_calculate(node)
            elif node.task_type == TaskType.COMPARE:
                return self._execute_compare(node)
            elif node.task_type == TaskType.RANK:
                return self._execute_rank(node)
            elif node.task_type == TaskType.AGGREGATE:
                return self._execute_aggregate(node)
            elif node.task_type == TaskType.SYNTHESIZE:
                return self._execute_synthesize(node)
            else:
                return ExecutionResult(
                    task_id=node.task_id,
                    success=False,
                    result=None,
                    error=f"未知任务类型: {node.task_type}"
                )
        except Exception as e:
            logger.error(f"任务执行失败 {node.task_id}: {e}")
            return ExecutionResult(
                task_id=node.task_id,
                success=False,
                result=None,
                error=str(e)
            )
    
    def _execute_query_db(self, node: TaskNode) -> ExecutionResult:
        query = node.params.get("query", node.description)
        
        result = self.query_agent.process_query(query, node.task_id, "task3")
        
        references = []
        if result.sql:
            references.append({
                "type": "sql",
                "content": result.sql,
                "description": "数据库查询语句"
            })
        
        return ExecutionResult(
            task_id=node.task_id,
            success=result.success,
            result={
                "data": result.data,
                "interpretation": result.interpretation.summary if result.interpretation else "",
                "images": [result.chart_result.file_path] if result.chart_result and result.chart_result.file_path else []
            },
            references=references
        )

    def _execute_visualize(self, node: TaskNode) -> ExecutionResult:
        query = node.params.get("query", node.description)
        result = self.query_agent.process_query(query, node.task_id, "task3")
        return ExecutionResult(
            task_id=node.task_id,
            success=result.success,
            result={
                "data": result.data,
                "interpretation": result.interpretation.summary if result.interpretation else "",
                "images": [result.chart_result.file_path] if result.chart_result and result.chart_result.file_path else []
            },
            references=[{"type": "sql", "content": result.sql}] if result.sql else []
        )
    
    def _execute_search_rag(self, node: TaskNode) -> ExecutionResult:
        query = node.params.get("query", node.description)
        
        rag_result = self.rag_service.query_with_context(query)
        
        references = []
        for source in rag_result.sources:
            references.append({
                "type": "document",
                "source": source.get("source", ""),
                "excerpt": source.get("highlight", ""),
                "score": source.get("score", 0)
            })
        
        return ExecutionResult(
            task_id=node.task_id,
            success=True,
            result={
                "answer": rag_result.answer,
                "confidence": rag_result.confidence
            },
            references=references
        )
    
    def _execute_calculate(self, node: TaskNode) -> ExecutionResult:
        dep_results = []
        for dep_id in node.dependencies:
            if dep_id in self.results:
                dep_results.append(self.results[dep_id].result)
        
        if not dep_results:
            return ExecutionResult(
                task_id=node.task_id,
                success=False,
                result=None,
                error="缺少依赖任务结果"
            )
        
        calculated_result = self._perform_calculation(dep_results)
        
        return ExecutionResult(
            task_id=node.task_id,
            success=True,
            result=calculated_result,
            references=[]
        )
    
    def _perform_calculation(self, data_list: List[Any]) -> Dict:
        results = {}
        
        for data in data_list:
            if isinstance(data, dict) and "data" in data:
                records = data["data"]
                if records:
                    for record in records:
                        for key, value in record.items():
                            if isinstance(value, (int, float)) and value != 0:
                                if key not in results:
                                    results[key] = []
                                results[key].append(value)
        
        summary = {}
        for key, values in results.items():
            if values:
                summary[key] = {
                    "count": len(values),
                    "sum": sum(values),
                    "avg": sum(values) / len(values)
                }
        
        return summary
    
    def _execute_compare(self, node: TaskNode) -> ExecutionResult:
        dep_results = []
        for dep_id in node.dependencies:
            if dep_id in self.results:
                dep_results.append(self.results[dep_id].result)
        
        comparison = self._compare_results(dep_results)
        
        return ExecutionResult(
            task_id=node.task_id,
            success=True,
            result=comparison,
            references=[]
        )
    
    def _compare_results(self, data_list: List[Any]) -> Dict:
        if len(data_list) < 2:
            return {"comparison": "数据不足，无法比较"}
        
        return {
            "comparison": f"比较了 {len(data_list)} 组数据",
            "data_count": [len(d.get("data", [])) if isinstance(d, dict) else 0 for d in data_list]
        }
    
    def _execute_rank(self, node: TaskNode) -> ExecutionResult:
        top_n = node.params.get("top_n", 10)
        indicator = node.params.get("indicator", "profit")
        
        query = f"利润排名前{top_n}的企业"
        result = self.query_agent.process_query(query, node.task_id, "task3")
        
        return ExecutionResult(
            task_id=node.task_id,
            success=result.success,
            result={
                "data": result.data[:top_n] if result.data else [],
                "interpretation": result.interpretation.summary if result.interpretation else ""
            },
            references=[{"type": "sql", "content": result.sql}] if result.sql else []
        )
    
    def _execute_aggregate(self, node: TaskNode) -> ExecutionResult:
        query = node.params.get("query", node.description)
        
        result = self.query_agent.process_query(query, node.task_id, "task3")
        
        return ExecutionResult(
            task_id=node.task_id,
            success=result.success,
            result={
                "data": result.data,
                "interpretation": result.interpretation.summary if result.interpretation else ""
            },
            references=[{"type": "sql", "content": result.sql}] if result.sql else []
        )
    
    def _execute_synthesize(self, node: TaskNode) -> ExecutionResult:
        all_results = []
        all_references = []
        
        for dep_id in node.dependencies:
            if dep_id in self.results:
                dep_result = self.results[dep_id]
                all_results.append(dep_result.result)
                if dep_result.references:
                    all_references.extend(dep_result.references)
        
        synthesized = self._synthesize_results(all_results)
        
        return ExecutionResult(
            task_id=node.task_id,
            success=True,
            result=synthesized,
            references=all_references
        )
    
    def _synthesize_results(self, results: List[Any]) -> Dict:
        summaries = []
        
        for i, result in enumerate(results):
            if isinstance(result, dict):
                if "interpretation" in result:
                    summaries.append(result["interpretation"])
                elif "answer" in result:
                    summaries.append(result["answer"])
                elif "comparison" in result:
                    summaries.append(result["comparison"])
        
        return {
            "summary": "\n".join(summaries) if summaries else "综合分析完成",
            "result_count": len(results)
        }
