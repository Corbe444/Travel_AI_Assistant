from unittest.mock import Mock

from decimal import Decimal

import pytest

from scripts.test_chat import chat_loop, display_response
from test_conversation_service import COMPLETE, conversation, extraction, say
from test_itinerary_planner import plan


def test_manual_rag_chat_reports_results_preserves_context_and_resets(monkeypatch, capsys):
    result = plan()
    result = result.model_copy(update={"diagnostics": result.diagnostics.model_copy(update={"semantic_status": "applied"})})
    service, provider, planner = conversation(extraction(**COMPLETE), extraction(country="GR"), result=result)
    inputs = iter(["Italia con tutti i dettagli", "/reset", "Grecia", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    session = Mock()
    chat_loop(service, session)
    output = capsys.readouterr().out
    assert "Ricerca semantica: applied" in output and "EUR 405.00" in output
    assert "Contesto azzerato" in output and "Informazioni mancanti" in output
    assert provider.calls[1][1].preferences.country is None
    assert planner.generate.call_count == 1
    assert session.rollback.call_count == session.execute.call_count == 2
    assert all(str(call.args[0]) == "SET TRANSACTION READ ONLY" for call in session.execute.call_args_list)


def test_manual_chat_recovers_database_failure_without_exposing_details(monkeypatch, capsys):
    service, provider, planner = conversation()
    inputs = iter(["Italia", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    session = Mock()
    session.execute.side_effect = RuntimeError("PRIVATE_CONNECTION_SECRET")
    chat_loop(service, session)
    assert session.rollback.call_count == 1 and not provider.calls and not planner.generate.called
    output = capsys.readouterr().out
    assert "Operazione non riuscita" in output and "PRIVATE_CONNECTION_SECRET" not in output


def test_display_reports_original_budget_components_full_calendar_and_semantic_scores(capsys):
    result = plan()
    trip = result.itineraries[0].model_copy(update={
        "relevance_score": Decimal("3.6"), "repetition_penalty": Decimal("0.45")})
    result = result.model_copy(update={"itineraries": [trip], "diagnostics": result.diagnostics.model_copy(
        update={"semantic_status": "applied"})})
    service, _, _ = conversation(extraction(**(COMPLETE | {"budget_amount": "500", "budget_unit": "per_person"})),
                                 extraction("generate_itinerary"), result=result)
    response = say(service)
    display_response(response, service.preferences)
    output = capsys.readouterr().out
    for expected in ["Budget originale: EUR 500.00 | Unita: per persona", "Budget complessivo calcolato: EUR 1000.00",
                     "Venezia (IT)", "2026-12-05 -> 2026-12-08", "Voli: EUR 240.00", "Albergo: EUR 165.00",
                     "Attivita: EUR 0.00", "Costo totale: EUR 405.00", "Residuo: EUR 595.00",
                     "Attivita distinte: 1", "Rilevanza semantica: 3.6000", "Penalita ripetizioni: 0.4500",
                     "Punteggio ranking: 3.1500", "Ricerca semantica: applied", "Esito: nuova generazione."]:
        assert expected in output
    for day in trip.days:
        assert f"{day.date.isoformat()} | {day.activity.name} [relax] | 16:00 +0100 - 17:00 +0100" in output
    display_response(say(service, state=response.state), service.preferences)
    assert "Esito: cache riutilizzata." in capsys.readouterr().out


@pytest.mark.parametrize("status", ["fallback", "not_requested"])
def test_display_does_not_label_category_scores_as_semantic(status, capsys):
    result = plan()
    result = result.model_copy(update={"diagnostics": result.diagnostics.model_copy(update={"semantic_status": status})})
    service, _, _ = conversation(extraction(**COMPLETE), result=result)
    display_response(say(service), service.preferences)
    output = capsys.readouterr().out
    assert f"Ricerca semantica: {status}" in output and "Rilevanza semantica:" not in output
    assert ("Fallback al ranking per categorie" in output) == (status == "fallback")


def test_display_blocked_requirements_never_prints_cached_proposals(capsys):
    service, _, _ = conversation(extraction(**COMPLETE), extraction(ambiguous=["budget_amount"]), result=plan())
    first = say(service)
    response = say(service, "Non so quale budget scegliere", first.state)
    display_response(response, service.preferences)
    output = capsys.readouterr().out
    assert "Budget complessivo calcolato: EUR 1000.00 (da confermare)" in output
    assert "Itinerari (catalogo sintetico)" not in output and "Costo totale:" not in output


def test_display_partial_requirements_computes_budget_without_needing_complete_trip(capsys):
    service, _, planner = conversation(extraction(budget_amount="250", budget_unit="per_person", travelers=3))
    display_response(say(service), service.preferences)
    output = capsys.readouterr().out
    assert "Budget complessivo calcolato: EUR 750.00" in output
    planner.generate.assert_not_called()
