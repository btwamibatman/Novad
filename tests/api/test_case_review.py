from types import SimpleNamespace

from sqlalchemy import select

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.services.documents.case_review import review_case_documents
from tests.api.test_cases import attach, make_case
from tests.conftest import TestingSessionLocal


def _seed_doc(filename: str, text: str, page: int = 1) -> int:
    with TestingSessionLocal() as db:
        user = db.scalar(select(User).order_by(User.id))
        assert user is not None
        doc = Document(
            user_id=user.id,
            filename=filename,
            stored_filename=filename,
            stored_path=f"test/{filename}",
            content_type="application/pdf",
            size_bytes=len(text.encode("utf-8")),
            status="processed",
        )
        db.add(doc)
        db.flush()
        db.add(DocumentChunk(document_id=doc.id, chunk_index=0, page_number=page, text=text))
        db.commit()
        return doc.id


def test_case_review_endpoint_detects_all_four_findings_and_enforces_ownership(client, other_client):
    bin_a = "050640001206"
    bin_b = "040540052601"
    bin_unknown = "050640001216"

    contract_id = _seed_doc(
        "contract.pdf",
        (
            f"ДОГОВОР ПОСТАВКИ № 12/03-П\n"
            f"г. Алматы, 01.03.2025 г.\n"
            f"Поставщик: ТОО «Альфа», БИН {bin_a}\n"
            f"Покупатель: ТОО «Бета», БИН {bin_b}\n"
            f"Общая стоимость договора составляет 1 000 000 тенге."
        ),
        page=1,
    )
    invoice_id = _seed_doc(
        "invoice.pdf",
        (
            f"СЧЕТ НА ОПЛАТУ № 55\n"
            f"Основание: к Договору № 99/03-П от 15.03.2025\n"
            f"Получатель: ТОО «Гамма», БИН {bin_unknown}\n"
            f"Итого к оплате: 1 500 000 тенге."
        ),
        page=2,
    )

    case_id = make_case(client, "Disputed supply")
    attach(client, case_id, contract_id)
    attach(client, case_id, invoice_id)

    # Foreign user gets 404
    assert other_client.get(f"/api/cases/{case_id}/review").status_code == 404

    res = client.get(f"/api/cases/{case_id}/review")
    assert res.status_code == 200
    data = res.json()
    assert data["case_id"] == case_id

    by_code = {f["code"]: f for f in data["findings"]}
    assert set(by_code) == {
        "invoice_exceeds_contract",
        "unknown_party_in_secondary",
        "contract_number_mismatch",
        "contract_date_mismatch",
    }
    for finding in by_code.values():
        assert finding["primary_document_name"] == "contract.pdf"
        assert finding["secondary_document_name"] == "invoice.pdf"
        assert finding["primary_quote"]
        assert finding["secondary_quote"]
        assert finding["primary_page"] == 1
        assert finding["secondary_page"] == 2

    assert by_code["invoice_exceeds_contract"]["params"] == {
        "invoice_amount": "1500000",
        "contract_amount": "1000000",
    }
    assert by_code["unknown_party_in_secondary"]["params"]["number"] == bin_unknown
    assert by_code["contract_number_mismatch"]["params"] == {"expected": "12/03-П", "found": "99/03-П"}
    assert by_code["contract_date_mismatch"]["params"] == {"expected": "2025-03-01", "found": "2025-03-15"}


def test_case_review_clean_and_empty_cases(client):
    bin_a = "050640001206"
    bin_b = "040540052601"

    empty_case = make_case(client, "Empty")
    res_empty = client.get(f"/api/cases/{empty_case}/review")
    assert res_empty.status_code == 200
    assert res_empty.json()["findings"] == []

    c_id = _seed_doc(
        "dogovor.pdf",
        f"ДОГОВОР № 10/25 от 10.04.2025\nБИН {bin_a}, БИН {bin_b}\nСумма договора: 2 000 000 тенге.",
    )
    i_id = _seed_doc(
        "schet.pdf",
        f"СЧЕТ НА ОПЛАТУ № 1\nк Договору № 10/25 от 10.04.2025\nБИН {bin_a}\nИтого к оплате: 1 000 000 тенге.",
    )
    clean_case = make_case(client, "Clean")
    attach(client, clean_case, c_id)
    attach(client, clean_case, i_id)

    res_clean = client.get(f"/api/cases/{clean_case}/review")
    assert res_clean.status_code == 200
    assert res_clean.json()["findings"] == []


def test_case_review_kk_and_ocr_garbage_resilience():
    bin_a = "050640001206"
    bin_b = "050640001226"
    chunks = {
        1: [SimpleNamespace(chunk_index=0, page_number=1, text=f"ШАРТ № 77\n15.05.2025 ж.\nБСН {bin_a}\nЖалпы сомасы 500 000 теңге.")],
        2: [SimpleNamespace(chunk_index=0, page_number=1, text=f"ТӨЛЕМ ШОТЫ № 3\nШарт № 78 от 16.05.2025\nБСН {bin_b}\nБарлығы: 700 000 теңге.")],
        3: [SimpleNamespace(chunk_index=0, page_number=1, text="")],
        4: [SimpleNamespace(chunk_index=0, page_number=1, text="№;%:?*()_+ \n 12..34..56 \n ###")],
    }
    names = {1: "shart.pdf", 2: "shot.pdf", 3: "empty.pdf", 4: "garbage.pdf"}
    findings = review_case_documents(chunks, names)
    codes = {f.code for f in findings}
    assert {"invoice_exceeds_contract", "unknown_party_in_secondary", "contract_number_mismatch", "contract_date_mismatch"} <= codes


def test_case_review_dedups_repeated_refs_and_ignores_bank_bin():
    bin_a = "050640001206"
    bin_bank = "050640001226"
    chunks = {
        1: [SimpleNamespace(chunk_index=0, page_number=1, text=f"ДОГОВОР № 77\n15.05.2025 г.\nБИН {bin_a}\nСумма договора 500 000 тенге.")],
        2: [SimpleNamespace(chunk_index=0, page_number=1, text=(
            f"АКТ № 3\nпо договору № 78\nРаботы выполнены по договору № 78\nБИН {bin_a}\n"
            f"Банк получателя: АО «Банк», БИН {bin_bank}\nИтого 400 000 тенге."
        ))],
    }
    findings = review_case_documents(chunks, {1: "contract.pdf", 2: "act.pdf"})
    codes = [f.code for f in findings]
    assert codes.count("contract_number_mismatch") == 1
    assert "unknown_party_in_secondary" not in codes
