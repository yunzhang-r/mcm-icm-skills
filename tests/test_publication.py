from types import SimpleNamespace

import pytest

from paper import locate, ref
from review import Audit
from review_publication import check_figure_labels, check_latex, check_pdf_content, extract_pdf_pages, read_svg_labels


def test_csv_claim_locator_rejects_ambiguous_cells(tmp_path):
    target = tmp_path / "metrics.csv"
    target.write_text("scenario_id,objective\nbase,18\nbase,19\n", encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one"):
        locate({"source": str(target), "where": {"scenario_id": "base"}, "field": "objective"})


def test_wrong_rendered_axis_units(tmp_path):
    svg = tmp_path / "figure.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>Cost (kg)</text></svg>', encoding="utf-8")
    audit = Audit()
    check_figure_labels(audit, "figure", read_svg_labels(svg), ["Total cost (cost units)"])
    assert audit.failed()
    assert "单位" in audit.issues[0]["recommendation"]


def test_latex_planted_author_size_crossref_and_bibliography():
    audit = Audit()
    check_latex(audit, r"\documentclass[10pt]{article}\author{Synthetic Test Identity}\ref{fig:missing}"
                r"\cite{missing-item}\label{duplicated}\label{duplicated}", "@misc{known,\n  year={2026}\n}")
    assert {issue["location"] for issue in audit.issues} == {
        "latex.anonymity", "latex.documentclass", "latex.label.fig:missing",
        "latex.label.duplicated", "bib.missing-item",
    }
    assert all(issue["impact"] for issue in audit.issues)


def test_wrong_pdf_claims_table_and_ai_are_detected(tmp_path):
    source = tmp_path / "result.json"
    source.write_text('{"objective": 18}', encoding="utf-8")
    claim = {"macro": "BOpt", "source": str(source), "pointer": "/objective", "sentence": "Nominal: {value}."}
    evidence = {"claims": [{"claim": claim, "source": ref(source), "value": 18, "display": "18"}],
                "table_rows": [{"row_prefix": "B Nominal Optimal", "claims": ["BOpt", "BOpt"]}]}
    manifest = {"year": 2027, "scope": "synthetic_practice", "control_number": "0000000"}
    audit = Audit()
    check_pdf_content(audit, ["Team # 0000000 Page 1\n2027 Summary Sheet synthetic. Nominal: 18.",
                              "Team # 0000000 Page 2\nB Nominal Optimal 18 18",
                              "Team # 0000000 Page 3\nReport on Use of AI OpenAI Codex"], "", manifest, evidence)
    assert not audit.failed()
    audit = Audit()
    check_pdf_content(audit, ["Team # 0000000 Page 7\n2026 summary. Nominal: 99.",
                              "Team # 0000000 Page 2\nB Nominal Optimal 18 99"],
                      "Synthetic Test Identity", manifest, evidence)
    assert {issue["location"] for issue in audit.issues} == {
        "pdf.page.1", "pdf.page.1.header", "pdf.anonymity", "pdf.ai_disclosure",
        "pdf.page.1.scope", "pdf.claim.BOpt", "pdf.result_table",
    }



@pytest.mark.parametrize(
    "header, cost, issues",
    [
        ("Team # 0123456              Page 1", "22", set()),
        ("Team # 0123456              Page 1", "27", {"pdf.claim.Weaker", "pdf.result_table"}),
        ("Team # 0123456              Page 1", "220", {"pdf.claim.Weaker", "pdf.result_table"}),
        ("Team # 0123456              Page 1", "22.5", {"pdf.claim.Weaker", "pdf.result_table"}),
        ("Team # 0123456              Page 1", "2 2", {"pdf.claim.Weaker", "pdf.result_table"}),
        ("Team # 0123456              Page 7", "22", {"pdf.page.1.header"}),
        ("Team # 0123457              Page 1", "22", {"pdf.page.1.header"}),
        ("Team # 012 3456             Page 1", "22", {"pdf.page.1.header"}),
    ],
)
def test_pdf_layout_preserves_words_digits_and_header_position(tmp_path, header, cost, issues):
    data = tmp_path / "result.json"
    data.write_text('{"objective": 22}', encoding="utf-8")
    claim = {"macro": "Weaker", "source": str(data), "pointer": "/objective",
             "sentence": "Weaker arc cost: {value} cost units."}
    evidence = {"claims": [{"claim": claim, "source": ref(data), "value": 22, "display": "22"}],
                "table_rows": [{"row_prefix": "D Weaker arc Optimal", "claims": ["Weaker", "Weaker"]}]}
    manifest = {"year": 2027, "scope": "synthetic_practice", "control_number": "0123456"}

    class Page:
        def __init__(self, layout):
            self.layout = layout

        def extract_text(self, *, extraction_mode="plain"):
            if extraction_mode == "layout":
                return self.layout
            return self.layout.replace("Team", "T eam").replace("Weaker", "W eaker")

    reader = SimpleNamespace(pages=[
        Page(f"\n{header}\n2027 Summary Sheet synthetic.\n"
             f"Weaker arc cost: {cost} cost units.\nD W eaker arc Optimal 999 999\n"
             f"D Weaker arc   Optimal 22   {cost}\nBody example: Team # 0123456 Page 1."),
        Page("Team # 0123456     Page 2\nReport on Use of AI. OpenAI Codex."),
    ])
    assert "T eam" in reader.pages[0].extract_text()
    assert "W eaker arc cost" in reader.pages[0].extract_text()
    audit = Audit()
    check_pdf_content(audit, extract_pdf_pages(reader), "", manifest, evidence)
    assert {issue["location"] for issue in audit.issues} == issues
