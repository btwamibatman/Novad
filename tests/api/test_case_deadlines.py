from datetime import date

from app.api.routes.cases import get_today_date
from app.main import app
from app.models.case import CaseFact
from tests.api.test_case_review import _seed_doc
from tests.api.test_cases import attach, make_case
from tests.conftest import TestingSessionLocal


def test_deadlines_endpoint_sorts_classifies_filters_reliable_and_isolates_users(client, other_client):
    doc1 = _seed_doc("testuser_doc1.pdf", "Contract 1")
    doc2 = _seed_doc("testuser_doc2.pdf", "Contract 2")
    case1 = make_case(client, "Case A")
    case2 = make_case(client, "Case B")
    attach(client, case1, doc1)
    attach(client, case2, doc2)

    with TestingSessionLocal() as db:
        db.add_all([
            CaseFact(
                case_id=case1, document_id=doc1, key="due_date", value="2025-03-05",
                unit="", quote="до 05.03.2025", page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
            CaseFact(
                case_id=case1, document_id=doc1, key="delivery_date", value="2025-03-17",
                unit="", quote="поставка 17.03.2025", page=2, chunk_index=0, text_matched=True, value_checked=True,
            ),
            CaseFact(
                case_id=case2, document_id=doc2, key="due_date", value="2025-04-01",
                unit="", quote="оплата до 01.04.2025", page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
            # Should be excluded: unreliable
            CaseFact(
                case_id=case1, document_id=doc1, key="due_date", value="2025-03-01",
                unit="", quote="unverified", page=1, chunk_index=0, text_matched=False, value_checked=True,
            ),
            # Should be excluded: contract_date, not due_date/delivery_date
            CaseFact(
                case_id=case1, document_id=doc1, key="contract_date", value="2025-02-01",
                unit="", quote="01.02.2025", page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
            # Self-check: malformed ISO date should be skipped safely without 500
            CaseFact(
                case_id=case2, document_id=doc2, key="delivery_date", value="not-a-date",
                unit="", quote="bad", page=1, chunk_index=0, text_matched=True, value_checked=True,
            ),
        ])
        db.commit()

    app.dependency_overrides[get_today_date] = lambda: date(2025, 3, 10)
    try:
        res = client.get("/api/cases/deadlines")
        assert res.status_code == 200
        items = res.json()
        assert [(i["date"], i["status"], i["days_remaining"]) for i in items] == [
            ("2025-03-05", "overdue", -5),
            ("2025-03-17", "soon", 7),
            ("2025-04-01", "later", 22),
        ]
        assert items[0]["case_name"] == "Case A"
        assert items[0]["document_name"] == "testuser_doc1.pdf"

        # Foreign user sees none of testuser's deadlines
        other_res = other_client.get("/api/cases/deadlines")
        assert other_res.status_code == 200
        assert other_res.json() == []
    finally:
        app.dependency_overrides.pop(get_today_date, None)
