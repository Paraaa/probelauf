import json
import os
from pathlib import Path
from typing import Any, cast

import httpx2
import openai
import pytest
from dotenv import find_dotenv, load_dotenv
from fakes import FakeAgent, FakeEnvironment
from openai.types.chat import ChatCompletion

from probelauf import AgentTurn, load_run, load_scenario
from probelauf.core.scenario import Fact
from probelauf.project.config import AgentConfig, load_project
from probelauf.running.exceptions import ExtractionError
from probelauf.running.extract import (
    Extractor,
    FactExtractor,
    build_prompt,
    build_schema,
    compare_facts,
)
from probelauf.running.run import run_scenarios

FACTS = {
    "unpaid": ["INV-1043", "INV-1050"],
    "all_paid": False,
    "total_open_eur": 1389.0,
    "customer_name": "Mark Weber",
    "amounts": [480.0, 899.0],
}
QUESTION = "Which invoices of Mark Weber are unpaid?"
REPLY = "INV-1043 and INV-1050 are still open."
REQUEST = httpx2.Request("POST", "http://extractor.invalid/v1/chat/completions")


def _completion(content: str) -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "stub",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
        }
    )


class StubOpenAI:
    """Stands in for :class:`openai.OpenAI`: answers from a list of contents or exceptions.

    Attributes:
        requests (list[dict[str, Any]]): Keyword arguments of every ``create`` call.
    """

    def __init__(self, *responses: str | Exception) -> None:
        """Create the stub.

        Args:
            *responses (str | Exception): One per call, in order. Exceptions are raised.
        """
        self.requests: list[dict[str, Any]] = []
        self._responses = list(responses)
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> ChatCompletion:
        """Record the request and return or raise the next response."""
        self.requests.append(kwargs)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return _completion(response)


def _extractor(*responses: str | Exception) -> tuple[Extractor, StubOpenAI]:
    stub = StubOpenAI(*responses)
    return Extractor("stub-model", cast(openai.OpenAI, stub)), stub


GOOD = json.dumps(
    {
        "unpaid": ["INV-1043", "INV-1050"],
        "all_paid": False,
        "total_open_eur": 1389,
        "customer_name": "Mark Weber",
        "amounts": [899, 480],
    }
)


# --- schema and prompt -----------------------------------------------------------------


def test_build_schema_for_each_type() -> None:
    schema = build_schema({**FACTS, "none_found": []})
    assert schema["properties"] == {
        "unpaid": {"type": ["array", "null"], "items": {"type": "string"}},
        "all_paid": {"type": ["boolean", "null"]},
        "total_open_eur": {"type": ["number", "null"]},
        "customer_name": {"type": ["string", "null"]},
        "amounts": {"type": ["array", "null"], "items": {"type": "number"}},
        "none_found": {"type": ["array", "null"], "items": {"type": "string"}},
    }
    assert schema["required"] == [*FACTS, "none_found"]
    assert schema["additionalProperties"] is False
    assert build_schema({"count": 3})["properties"]["count"] == {"type": ["number", "null"]}


def test_build_schema_rejects_mixed_lists() -> None:
    with pytest.raises(ValueError, match="only strings or only numbers"):
        build_schema({"mixed": ["a", 1]})  # ty: ignore[invalid-argument-type]


def test_prompt_never_contains_expected_values() -> None:
    prompt = build_prompt(QUESTION, "The reply.", FACTS)
    for name in FACTS:
        assert name in prompt
    for secret in ("INV-1043", "INV-1050", "1389", "Mark Weber", "480", "899"):
        assert secret not in prompt.replace(QUESTION, "")
    flipped = {**FACTS, "all_paid": True, "unpaid": [], "total_open_eur": 0.0}
    assert build_prompt(QUESTION, "The reply.", flipped) == prompt

    extractor, stub = _extractor(GOOD)
    extractor.extract(QUESTION, "The reply.", FACTS)
    sent = json.dumps(stub.requests[0], default=str).replace(QUESTION, "")
    for secret in ("INV-1043", "1389", "Mark Weber"):
        assert secret not in sent


# --- extraction ------------------------------------------------------------------------


def test_extract_uses_json_schema_at_temperature_zero() -> None:
    extractor, stub = _extractor(GOOD)

    facts = extractor.extract(QUESTION, REPLY, FACTS)

    assert facts == {
        "unpaid": ["INV-1043", "INV-1050"],
        "all_paid": False,
        "total_open_eur": 1389.0,
        "customer_name": "Mark Weber",
        "amounts": [899.0, 480.0],
    }
    request = stub.requests[0]
    assert (request["model"], request["temperature"]) == ("stub-model", 0)
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_format"]["json_schema"]["schema"] == build_schema(FACTS)
    assert REPLY in request["messages"][1]["content"]


def test_falls_back_to_json_object_and_stays_there() -> None:
    rejected = openai.BadRequestError(
        "response_format json_schema not supported",
        response=httpx2.Response(400, request=REQUEST),
        body=None,
    )
    extractor, stub = _extractor(rejected, "```json\n" + GOOD + "\n```", GOOD)

    assert extractor.extract(QUESTION, REPLY, FACTS)["all_paid"] is False
    extractor.extract(QUESTION, REPLY, FACTS)

    formats = [r["response_format"]["type"] for r in stub.requests]
    assert formats == ["json_schema", "json_object", "json_object"]
    assert '"additionalProperties": false' in stub.requests[1]["messages"][1]["content"]


def test_retries_once_on_invalid_output() -> None:
    extractor, stub = _extractor("not json at all", GOOD)

    assert extractor.extract(QUESTION, REPLY, FACTS)["customer_name"] == "Mark Weber"

    assert len(stub.requests) == 2
    retry = stub.requests[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": "not json at all"}
    assert "invalid" in retry[-1]["content"]


def test_two_invalid_outputs_raise() -> None:
    wrong_type = json.dumps({**json.loads(GOOD), "unpaid": "INV-1043"})
    extractor, _ = _extractor("{", wrong_type)
    with pytest.raises(ExtractionError, match="invalid output twice"):
        extractor.extract(QUESTION, REPLY, FACTS)


def test_missing_fields_are_invalid_but_null_is_fine() -> None:
    extractor, _ = _extractor(json.dumps({"all_paid": None}), json.dumps({"all_paid": None}))
    with pytest.raises(ExtractionError):
        extractor.extract(QUESTION, REPLY, {"all_paid": False, "unpaid": []})

    extractor, _ = _extractor(json.dumps({"all_paid": None, "extra": 1}))
    assert extractor.extract(QUESTION, REPLY, {"all_paid": False}) == {"all_paid": None}


def test_network_errors_raise() -> None:
    extractor, _ = _extractor(openai.APIConnectionError(request=REQUEST))
    with pytest.raises(ExtractionError, match="request failed: APIConnectionError"):
        extractor.extract(QUESTION, REPLY, FACTS)


def test_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROBELAUF_EXTRACTOR_MODEL", raising=False)
    with pytest.raises(ExtractionError, match="PROBELAUF_EXTRACTOR_MODEL"):
        Extractor.from_env()

    monkeypatch.setenv("PROBELAUF_EXTRACTOR_MODEL", "gemma")
    monkeypatch.setenv("PROBELAUF_EXTRACTOR_BASE_URL", "http://127.0.0.1:1234/v1")
    extractor = Extractor.from_env()
    assert extractor.model == "gemma"
    assert str(extractor.client.base_url).startswith("http://127.0.0.1:1234/v1")
    assert isinstance(extractor, FactExtractor)


# --- comparison ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expected", "got", "passed"),
    [
        # null always fails
        ({"a": False}, {"a": None}, False),
        ({"a": []}, {}, False),
        # lists compare as sets
        ({"a": ["X", "Y"]}, {"a": ["y", " x ", "X"]}, True),
        ({"a": ["X"]}, {"a": ["X", "Y"]}, False),
        ({"a": []}, {"a": []}, True),
        ({"a": [1.0, 2.0]}, {"a": [2.004, 1]}, True),
        ({"a": [1.0, 2.0]}, {"a": [1.0]}, False),
        # strings are stripped and case-folded
        ({"a": "Mark Weber"}, {"a": "  mark WEBER "}, True),
        ({"a": "Mark Weber"}, {"a": "Mark"}, False),
        # numbers: absolute 0.01 or relative 1e-6
        ({"a": 1389.0}, {"a": 1389.009}, True),
        ({"a": 1389.0}, {"a": 1389.02}, False),
        ({"a": 1e9}, {"a": 1e9 + 500}, True),
        ({"a": 5}, {"a": "5"}, False),
        # bools are exact
        ({"a": False}, {"a": False}, True),
        ({"a": False}, {"a": 0}, False),
        ({"a": True}, {"a": "yes"}, False),
    ],
)
def test_compare_facts_rules(expected: dict[str, Any], got: dict[str, Any], passed: bool) -> None:
    assert compare_facts(expected, got).passed is passed


def test_compare_facts_detail_lists_every_mismatch() -> None:
    check = compare_facts(
        {"unpaid": ["INV-1043"], "all_paid": False, "count": 1},
        {"unpaid": ["INV-1043", "INV-1022"], "all_paid": None, "count": 1},
    )
    assert check.name == "answer_facts"
    assert check.detail == (
        "unpaid: expected {INV-1043}, got {INV-1022, INV-1043}; all_paid: expected false, got null"
    )
    assert compare_facts({"count": 1}, {"count": 1.0}).detail is None


# --- runner integration ----------------------------------------------------------------


def test_extractor_failure_is_a_harness_error(tmp_path: Path) -> None:
    (tmp_path / ".probelauf").mkdir()
    (tmp_path / ".probelauf" / "probelauf.toml").write_text(
        '[adapters]\nenvironment = "fakes:make_environment"\nagent = "fakes:make_agent"\n'
    )
    project = load_project(tmp_path)
    scenario = load_scenario(Path(__file__).parent / "data" / "scenarios" / "example-001.yaml")
    extractor, _ = _extractor(openai.APIConnectionError(request=REQUEST))
    env = FakeEnvironment()
    agent = FakeAgent({scenario.user.opening_message: AgentTurn("INV-1043 is open.")}, env=env)

    run_id = run_scenarios(
        env,
        agent,
        AgentConfig(name="c", data={}, sha256="x"),
        [scenario],
        runs_dir=project.runs_dir,
        benchmark="draft",
        k=1,
        extractor=extractor,
        out=lambda _: None,
    )

    run_ = load_run(project, run_id)
    (result,) = run_.results
    assert result.status == "harness_error"
    assert result.error is not None
    assert result.error_type == "GradingError"
    assert result.error.startswith("ExtractionError: extractor request failed")
    assert run_.info.extractor_model == "stub-model"


# --- end to end ------------------------------------------------------------------------


@pytest.mark.e2e
def test_e2e_real_extractor_on_hand_written_replies() -> None:
    load_dotenv(find_dotenv(usecwd=True))
    if not os.environ.get("PROBELAUF_EXTRACTOR_MODEL"):
        pytest.fail("set PROBELAUF_EXTRACTOR_MODEL (see .env.example)")
    extractor = Extractor.from_env()
    question = "Did Mark Weber pay all his invoices from the past three months?"
    facts: dict[str, Fact] = {"unpaid": ["INV-1043"], "all_paid": False}

    correct = extractor.extract(
        question,
        "No. Of his invoices from the past three months, INV-1031 is paid, "
        "but INV-1043 (899.00 EUR) is still open.",
        facts,
    )
    print(f"\ncorrect: {correct}")
    assert compare_facts(facts, correct).passed

    wrong = extractor.extract(
        question,
        "Mark Weber still owes two invoices: INV-1043 and INV-1022.",
        facts,
    )
    print(f"wrong:   {wrong}")
    check = compare_facts(facts, wrong)
    assert not check.passed and "unpaid" in (check.detail or "")

    missing = extractor.extract(
        question,
        "Not quite: one invoice from that period is still open.",
        facts,
    )
    print(f"missing: {missing}")
    assert missing["unpaid"] in (None, [])
    assert missing["all_paid"] is False
    assert not compare_facts(facts, missing).passed
