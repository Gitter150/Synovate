from synovate.assessment import ground_analysis


def test_comparisons_use_only_the_selected_work_passages_in_the_packet():
    proposal = [{"id": "claim"}]
    works = [{"id": "repo"}, {"id": "paper"}]
    packet = [{"id": "file", "work": "repo", "access": "code_inspected"},
              {"id": "abstract", "work": "paper", "access": "abstract_only"}]
    row = {"work": "repo", "claim": "claim", "relationship": "supported_difference", "reason": "Original reason"}
    result = ground_analysis({"comparisons": [
        {**row, "evidence": ["not-supplied", "abstract", "file", "file"]},
        {**row, "evidence": ["abstract"]},
        {**row, "work": "paper", "evidence": ["abstract"]},
    ], "candidates": [], "follow_up": [], "gaps": ["Uncited conclusion"]}, proposal, works, packet)
    assert result["comparisons"][0]["evidence"] == ["file"]
    assert result["comparisons"][0]["relationship"] == "supported_difference"
    assert result["comparisons"][1]["evidence"] == []
    assert [row["relationship"] for row in result["comparisons"][1:]] == ["unknown", "unknown"]
    assert result["gaps"] == []


def test_only_proposal_grounded_ideas_with_distinct_public_queries_reach_counter_search():
    proposal = [{"id": "claim"}]
    packet = [{"id": "source", "work": "paper", "access": "abstract_only"}]
    a = {"source": "crossref", "terms": "calibration leakage"}
    b = {"source": "github", "terms": "threshold selection"}
    ideas = [
        {"evidence": ["source"], "queries": [a, b]},
        {"evidence": ["claim", "source"], "queries": [a, {**b, "terms": a["terms"]}]},
        {"evidence": ["claim", "source"], "queries": [a, b]},
    ]
    result = ground_analysis({"comparisons": [], "candidates": ideas,
                              "follow_up": [{"source": "github", "terms": "secret@example.com"}]},
                             proposal, [{"id": "paper"}], packet)
    assert result["candidates"] == ideas[-1:]
    assert result["follow_up"] == []
