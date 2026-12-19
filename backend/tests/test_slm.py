import asyncio
import json

import httpx
import pytest
import respx
from helpers import NOW, cfg, flat, ramp
from nowcast.config import OllamaModel, Settings, parse_models
from nowcast.engine.analysis import analyse_spot
from nowcast.schema import Assessment, ModelRun
from nowcast.slm.client import ask_all, parse_answer
from nowcast.slm.ensemble import synthesize, weighted_median
from nowcast.slm.facts import build_facts, chance_range
from nowcast.slm.pipeline import Job, ModelPipeline

URL = "http://ollama.test"
RULES = Assessment(
    risk_level="clear",
    rain_probability_adjusted=20,
    source_discrepancy_note="Rules note.",
    actionable_summary="Rules summary.",
)


def answer(level="clear", chance=20, eta=None, note="n", summary="s"):
    return {
        "risk_level": level,
        "shift_eta_minutes": eta,
        "rain_probability_adjusted": chance,
        "source_discrepancy_note": note,
        "actionable_summary": summary,
    }


def run(model, weight=1.0, **kw):
    return ModelRun(
        model=model, weight=weight, ok=True, seconds=1, answer=Assessment(**answer(**kw))
    )


def chat_reply(content):
    return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})


# --- config -------------------------------------------------------------------------------------


def test_model_list_with_weights():
    assert parse_models("qwen3:4b=1.5, llama3.2:3b,,phi4-mini=bad") == [
        OllamaModel("qwen3:4b", 1.5),
        OllamaModel("llama3.2:3b"),
        OllamaModel("phi4-mini"),
    ]


# --- ensemble -----------------------------------------------------------------------------------


def test_one_in_three_voting_warning_wins():
    final = synthesize(
        [run("a"), run("b"), run("c", level="warning", eta=40, summary="Go in.")],
        RULES,
        (0, 100),
        NOW,
    )
    assert (final.risk_level, final.shift_eta_minutes, final.method) == ("warning", 40, "ensemble")
    assert final.actionable_summary == "Go in."


def test_a_light_lone_voice_does_not_win():
    runs = [run("a", 2), run("b", 2), run("c", 0.5, level="severe")]
    assert synthesize(runs, RULES, (0, 100), NOW).risk_level == "clear"


def test_models_never_go_below_the_rules():
    rules = RULES.model_copy(update={"risk_level": "watch", "shift_eta_minutes": 50})
    final = synthesize([run("a"), run("b")], rules, (0, 100), NOW)
    assert (final.risk_level, final.shift_eta_minutes) == ("watch", 50)
    assert final.actionable_summary == "Rules summary."  # nobody voted watch: rules speak


def test_rain_chance_is_weighted_median_clamped_to_sources():
    runs = [run("a", chance=10), run("b", chance=60), run("c", 3, chance=90)]
    assert synthesize(runs, RULES, (0, 100), NOW).rain_probability_adjusted == 90
    assert synthesize(runs, RULES, (20, 70), NOW).rain_probability_adjusted == 70
    assert weighted_median([(10, 1), (60, 1)]) == 10


def test_no_valid_answers_falls_back_to_rules():
    failed = [ModelRun(model="a", weight=1, ok=False, seconds=0, error="Ollama is not running")]
    final = synthesize(failed, RULES, (0, 100), NOW)
    assert final.method == "rules" and final.actionable_summary == "Rules summary."
    assert final.runs == failed


# --- client -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        json.dumps(answer(chance=150)),
        json.dumps(answer(level="stormy")),
        json.dumps(answer(eta=-5)),
        json.dumps({"risk_level": "watch"}),
        json.dumps(answer(note="")),
    ],
)
def test_invalid_answer_rejected(text):
    with pytest.raises((ValueError, TypeError)):
        parse_answer(text)


def test_answer_cleanup():
    raw = "<think>hmm</think>```json\n" + json.dumps(answer(eta=30)) + "\n```"
    assert parse_answer(raw).shift_eta_minutes is None  # clear never has an ETA


@respx.mock
async def test_fan_out_drops_invalid_and_keeps_others():
    def reply(request):
        model = json.loads(request.content)["model"]
        return chat_reply("garbage" if model == "bad" else json.dumps(answer("watch", eta=30)))

    route = respx.post(f"{URL}/api/chat").mock(side_effect=reply)
    async with httpx.AsyncClient() as c:
        runs = await ask_all(c, URL, [OllamaModel("good"), OllamaModel("bad")], {"x": 1}, 5)
    assert [r.ok for r in runs] == [True, False] and runs[1].error.startswith("invalid answer")
    body = json.loads(route.calls[0].request.content)
    assert body["format"]["required"][0] == "risk_level" and body["stream"] is False
    assert json.loads(body["messages"][1]["content"]) == {"x": 1}
    final = synthesize(runs, RULES, (0, 100), NOW)
    assert final.risk_level == "watch" and final.method == "ensemble"


@respx.mock
async def test_offline_falls_back_immediately():
    respx.post(f"{URL}/api/chat").mock(side_effect=httpx.ConnectError("refused"))
    async with httpx.AsyncClient() as c:
        runs = await asyncio.wait_for(
            ask_all(c, URL, [OllamaModel("a"), OllamaModel("b")], {}, 60), timeout=1
        )
    assert {r.error for r in runs} == {"Ollama is not running"}
    assert synthesize(runs, RULES, (0, 100), NOW).method == "rules"


@respx.mock
async def test_timeout_drops_only_the_slow_model():
    async def reply(request):
        if json.loads(request.content)["model"] == "slow":
            await asyncio.sleep(5)
        return chat_reply(json.dumps(answer("watch", eta=20)))

    respx.post(f"{URL}/api/chat").mock(side_effect=reply)
    async with httpx.AsyncClient() as c:
        runs = await ask_all(c, URL, [OllamaModel("fast"), OllamaModel("slow")], {}, 0.2)
    assert runs[0].ok and runs[1].error == "timed out after 0.2 s"


# --- facts and pipeline -------------------------------------------------------------------------


def test_facts_carry_engine_results_and_leave_unknowns_out():
    series = [flat("GFS"), ramp("ICON", "surface_pressure", {0: 1010.0, 2: 1007.0})]
    series[0].hourly[4].cape = None
    analysis = analyse_spot(1, series, NOW, cfg())
    facts = build_facts("Center", series, analysis, NOW, cfg())
    assert facts["shifts_detected"][0]["shown_by"] == ["ICON"]
    assert facts["shifts_detected"][0]["not_shown_by"] == ["GFS"]
    assert facts["consensus_score"] == analysis.consensus.consensus_score
    assert facts["engine_risk_level"] == "watch"
    first = facts["sources"][0]["hours"][0]
    assert "cape_j_per_kg" not in first and first["in_minutes"] == 50
    assert facts["sources"][1]["largest_changes"]["pressure"]["2h"] == -3.0
    assert chance_range(series, NOW, cfg()) == (5, 5)


async def test_pipeline_runs_urgent_first_and_skips_stale():
    done = []
    settings = Settings(ollama_models=[OllamaModel("m")], ollama_url=URL)
    stale = {3}

    async def on_result(job, final):
        done.append((job.spot_id, final.method))

    pipe = ModelPipeline(settings, on_result, lambda job: job.spot_id not in stale)
    pipe.status["installed"] = ["m:latest"]
    for spot_id, urgent in ((1, False), (2, True), (3, False)):
        pipe.submit(Job(spot_id, NOW, {}, RULES, (0, 100), urgent))
    with respx.mock:
        respx.post(f"{URL}/api/chat").mock(return_value=chat_reply(json.dumps(answer("watch"))))
        worker = asyncio.create_task(pipe.run())
        await asyncio.wait_for(pipe.queue.join(), 2)
        worker.cancel()
    assert done == [(2, "ensemble"), (1, "ensemble")]
    assert pipe.status["last_round"]["models"][0]["ok"]


@respx.mock
async def test_no_jobs_while_ollama_is_missing_or_lacks_the_model():
    pipe = ModelPipeline(Settings(ollama_models=[OllamaModel("m")], ollama_url=URL), None, None)
    tags = respx.get(f"{URL}/api/tags").mock(side_effect=httpx.ConnectError("refused"))
    await pipe.probe(now=0)
    pipe.submit(Job(1, NOW, {}, RULES, (0, 100)))
    assert pipe.enabled and not pipe.ready and pipe.queue.empty()
    tags.mock(return_value=httpx.Response(200, json={"models": [{"name": "other:latest"}]}))
    await pipe.probe(now=30)  # not yet: once a minute
    assert tags.call_count == 1
    await pipe.probe(now=61)
    assert not pipe.ready
    tags.mock(return_value=httpx.Response(200, json={"models": [{"name": "m:latest"}]}))
    await pipe.probe(now=122)
    pipe.submit(Job(1, NOW, {}, RULES, (0, 100)))
    assert pipe.ready and pipe.queue.qsize() == 1


def test_pipeline_disabled_without_models():
    pipe = ModelPipeline(Settings(ollama_models=[]), None, None)
    pipe.submit(Job(1, NOW, {}, RULES, (0, 100)))
    assert not pipe.enabled and pipe.queue.empty()
