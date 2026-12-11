import pytest

from app.services.documents.doc_type import document_type


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ДОГОВОР ПОСТАВКИ № 15\nг. Астана", "contract"),
        ("Дополнительное соглашение № 2\nк договору поставки № 15", "addendum"),
        ("АКТ выполненных работ (оказанных услуг)\nпо договору № 15", "act"),
        ("Счет на оплату № 7 от 01.04.2026\nДоговор № 15", "invoice"),
        ("СЧЕТ-ФАКТУРА № 118", "invoice"),
        ("ДОВЕРЕННОСТЬ № 4\nг. Алматы", "power_of_attorney"),
        ("ПРЕТЕНЗИЯ\nо просрочке оплаты по договору № 15", "claim"),
        ("ТАУАРЛАРДЫ ЖЕТКІЗУ ШАРТЫ № 15", "contract"),
        ("Төлем шоты № 3", "invoice"),
        ("SERVICE AGREEMENT\nbetween", "contract"),
        ("Протокол собрания участников", "other"),
        ("", "unknown"),
        ("   \n  ", "unknown"),
    ],
)
def test_document_type_from_title(text, expected):
    assert document_type(text) == expected


def test_body_mentions_do_not_change_the_type():
    text = "ДОГОВОР ПОСТАВКИ\n\n\n\n" + "Оплата по счету после подписания акта. " * 20
    assert document_type(text) == "contract"
