# -*- coding: utf-8 -*-
"""Offline unit tests for Stage 4 RAG store, LLM case generator, and failure log diagnoser."""

from pathlib import Path
import pytest

from ai_engine.case_generator import generate_test_cases, render_pytest_skeleton
from ai_engine.llm_client import LLMClient, LLMConfig
from ai_engine.log_diagnoser import diagnose_artifact_file
from ai_engine.rag_store import LocalRagStore


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_FAILURE = PROJECT_ROOT / "data" / "sample_failure.json"


@pytest.mark.unit
def test_rag_retrieves_expected_kb_docs():
    """Verify TF-IDF RAG store ranks the matching troubleshooting KB doc as Top-1."""
    store = LocalRagStore()

    hits_plc = store.retrieve("液位数值一直显示 ##.## 且拖动滑块无变化", top_k=3)
    assert hits_plc and hits_plc[0].doc.doc_id == "KB-001"

    hits_svg = store.retrieve("Locator.inner_text Error: Node is not an HTMLElement SVG", top_k=3)
    assert hits_svg and hits_svg[0].doc.doc_id == "KB-003"

    hits_slider = store.retrieve("noUiSlider aria-valuenow unchanged after immediate click", top_k=3)
    assert hits_slider and hits_slider[0].doc.doc_id == "KB-002"


@pytest.mark.unit
def test_case_generator_schema_and_pytest_render():
    """Verify generated TestSuitePlan validates via Pydantic and renders syntactically valid Pytest code."""
    client = LLMClient(LLMConfig(api_key=""))
    plan, source = generate_test_cases(
        "水箱液位监控面板支持 0~100% 滑块调节、水泵启停开关与液位超限告警灯联动。",
        client=client,
        force_mock=True,
    )

    assert source == "mock"
    assert len(plan.cases) >= 4
    assert any(c.category == "boundary" for c in plan.cases)

    code = render_pytest_skeleton(plan)
    compile(code, "<generated_pytest>", "exec")
    assert "def test_" in code


@pytest.mark.unit
def test_log_diagnoser_with_rag_produces_valid_report():
    """Verify failure log diagnoser combines sample_failure.json with RAG hits into a valid report."""
    store = LocalRagStore()
    client = LLMClient(LLMConfig(api_key=""))

    report, chunks, source = diagnose_artifact_file(
        SAMPLE_FAILURE,
        rag_store=store,
        client=client,
        force_mock=True,
    )

    assert source == "mock"
    assert chunks and chunks[0].doc.doc_id == "KB-002"
    assert "KB-002" in report.matched_kb_ids
    assert report.confidence in ("high", "medium", "low")
    assert len(report.action_items) >= 1
