from app.models.case import CaseFact
from tests.api.test_case_review import _seed_doc
from tests.api.test_cases import attach, make_case
from tests.conftest import TestingSessionLocal


def test_case_report_md_and_html_include_sections_escape_xss_and_enforce_ownership(client, other_client):
    bin_a = "050640001206"
    bin_b = "050640001216"

    contract_id = _seed_doc(
        "contract.pdf",
        (
            f"ДОГОВОР № 10/25\n01.03.2025\n"
            f"Поставщик: ТОО «Альфа» <script>alert(1)</script>, БИН {bin_a}\n"
            f"Общая стоимость договора: 1 000 000 тенге."
        ),
        page=1,
    )
    invoice_id = _seed_doc(
        "invoice.pdf",
        (
            f"СЧЕТ НА ОПЛАТУ № 5\nк Договору № 99/25 от 02.03.2025\n"
            f"Получатель: ТОО «Бета», БИН {bin_b}\n"
            f"Итого к оплате: 1 500 000 тенге."
        ),
        page=2,
    )

    case_id = make_case(client, "Case <script>alert(2)</script>")
    attach(client, case_id, contract_id)
    attach(client, case_id, invoice_id)

    with TestingSessionLocal() as db:
        db.add_all([
            CaseFact(
                case_id=case_id, document_id=contract_id, key="total_amount",
                value="1000000", unit="KZT", quote="1 000 000 <script>x</script>",
                page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
            CaseFact(
                case_id=case_id, document_id=invoice_id, key="total_amount",
                value="1500000", unit="KZT", quote="1 500 000",
                page=2, chunk_index=0, text_matched=True, value_checked=True,
            ),
            CaseFact(
                case_id=case_id, document_id=contract_id, key="contract_date",
                value="2025-03-01", unit="", quote="01.03.2025",
                page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
        ])
        db.commit()

    # Ownership: foreign user gets 404
    assert other_client.get(f"/api/cases/{case_id}/report?format=md").status_code == 404
    assert other_client.get(f"/api/cases/{case_id}/report?format=html").status_code == 404

    # Markdown report
    md_res = client.get(f"/api/cases/{case_id}/report?format=md")
    assert md_res.status_code == 200
    assert "text/markdown" in md_res.headers["content-type"]
    md = md_res.text
    assert "## Участники" in md
    assert bin_a in md and bin_b in md
    assert "## Сверка документов (без ИИ)" in md
    assert "invoice_exceeds_contract" in md
    assert "стр. 1" in md and "стр. 2" in md
    assert "## Противоречия" in md
    assert "## Хронология" in md
    assert "2025-03-01" in md

    # HTML report escapes <script>
    html_res = client.get(f"/api/cases/{case_id}/report?format=html")
    assert html_res.status_code == 200
    assert "text/html" in html_res.headers["content-type"]
    html = html_res.text
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html


def test_case_report_empty_case_and_invalid_format(client):
    case_id = make_case(client, "Empty report")
    res = client.get(f"/api/cases/{case_id}/report?format=html")
    assert res.status_code == 200
    assert "Empty report" in res.text
    assert client.get(f"/api/cases/{case_id}/report?format=pdf").status_code == 422
