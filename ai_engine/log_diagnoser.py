# -*- coding: utf-8 -*-
"""RAG-assisted automated test failure diagnoser producing structured root-cause reports."""

import json
from pathlib import Path
from typing import List, Literal, Tuple
from pydantic import BaseModel

from ai_engine.llm_client import LLMClient
from ai_engine.rag_store import LocalRagStore, RetrievedChunk


class DiagnosisReport(BaseModel):
    """Structured root-cause diagnosis output for a failed test artifact."""

    test_name: str
    summary: str
    suspected_root_cause: str
    confidence: Literal["high", "medium", "low"]
    matched_kb_ids: List[str]
    action_items: List[str]


SYSTEM_PROMPT = """你是一位资深的工业自动化测试（Playwright / Pytest / HMI）故障诊断专家。
你会收到一条失败用例的现场信息（用例名称、Traceback、浏览器 Console 日志、JS 报错）以及从本地故障知识库检索到的参考条目。
请结合这两部分信息，严格输出如下结构的合法 JSON 对象：
{
  "test_name": "失败用例名",
  "summary": "一句话故障现象总结",
  "suspected_root_cause": "清晰、可落地的根因分析（优先结合知识库与报错堆栈）",
  "confidence": "high | medium | low 三选一",
  "matched_kb_ids": ["命中的知识库编号，如 KB-002"],
  "action_items": ["具体排查或修复步骤1", "步骤2"]
}
不要输出 JSON 以外的多余文字。"""


def _build_query_from_failure(failure_payload: dict) -> str:
    parts = [
        failure_payload.get("test_name", ""),
        failure_payload.get("traceback", ""),
        " ".join(failure_payload.get("page_errors", [])),
        " ".join(str(item.get("text", "")) for item in failure_payload.get("console_logs", [])),
    ]
    return "\n".join(p for p in parts if p)


def _build_mock_diagnosis(failure_payload: dict, chunks: List[RetrievedChunk]) -> dict:
    """Deterministic RAG-grounded fallback diagnosis used in offline/CI mode."""
    test_name = failure_payload.get("test_name", "unknown_test")
    top = chunks[0] if chunks else None
    matched_ids = [ch.doc.doc_id for ch in chunks if ch.score > 0.05]

    if top and top.score > 0.05:
        confidence: Literal["high", "medium", "low"] = "high" if top.score >= 0.20 else "medium"
        return {
            "test_name": test_name,
            "summary": f"命中历史故障模式 [{top.doc.doc_id}]：{top.doc.title}",
            "suspected_root_cause": top.doc.root_cause,
            "confidence": confidence,
            "matched_kb_ids": matched_ids or [top.doc.doc_id],
            "action_items": [
                top.doc.solution,
                "打开对应失败截图与 Console 日志复核具体失败时刻页面状态。",
            ],
        }

    return {
        "test_name": test_name,
        "summary": "未匹配到高相似度历史知识条目，建议结合 Traceback 与失败截图人工复核。",
        "suspected_root_cause": "可能为新出现的业务断言失败、元素选择器变更或环境瞬时波动。",
        "confidence": "low",
        "matched_kb_ids": matched_ids,
        "action_items": [
            "检查失败截图中的界面控件状态与数据读数。",
            "使用 pytest -v --headed --slowmo 300 复现单条失败用例。",
        ],
    }


def diagnose_failure(
    failure_payload: dict,
    rag_store: LocalRagStore,
    client: LLMClient,
    top_k: int = 3,
    force_mock: bool = False,
) -> Tuple[DiagnosisReport, List[RetrievedChunk], str]:
    """Retrieve relevant KB entries and ask LLM to output a structured DiagnosisReport."""
    query = _build_query_from_failure(failure_payload)
    chunks = rag_store.retrieve(query, top_k=top_k)
    kb_context = rag_store.format_context(chunks)

    user_prompt = (
        f"### 失败用例现场\n"
        f"- 用例名称: {failure_payload.get('test_name', '')}\n"
        f"- 页面 URL: {failure_payload.get('url', '')}\n"
        f"- Page Errors: {json.dumps(failure_payload.get('page_errors', []), ensure_ascii=False)}\n"
        f"- Console Logs: {json.dumps(failure_payload.get('console_logs', []), ensure_ascii=False)}\n"
        f"- Traceback:\n{failure_payload.get('traceback', '')}\n\n"
        f"### 本地知识库检索结果（Top-{top_k}）\n{kb_context}"
    )

    raw_dict, source = client.chat_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        fallback_builder=lambda: _build_mock_diagnosis(failure_payload, chunks),
        force_mock=force_mock,
    )
    report = DiagnosisReport.model_validate(raw_dict)
    return report, chunks, source


def diagnose_artifact_file(
    json_path: Path,
    rag_store: LocalRagStore,
    client: LLMClient,
    force_mock: bool = False,
) -> Tuple[DiagnosisReport, List[RetrievedChunk], str]:
    """Load a failure JSON artifact from disk and return its structured diagnosis."""
    payload = json.loads(Path(json_path).read_text(encoding="utf-8"))
    return diagnose_failure(payload, rag_store=rag_store, client=client, force_mock=force_mock)
