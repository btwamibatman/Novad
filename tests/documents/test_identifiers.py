from app.services.documents.identifiers import check_digit, classify, find_identifiers


def make_number(prefix11: str) -> str:
    digit = check_digit(prefix11)
    assert digit is not None, "pick another prefix"
    return prefix11 + str(digit)


def valid_iin() -> str:
    return make_number("90010130000")  # born 1990-01-01, 7th digit 3 = male, 1900s


def valid_bin() -> str:
    return make_number("10024050000")  # 5th digit 4 = legal entity


def test_valid_iin_and_bin_are_classified():
    assert classify(valid_iin()) == "IIN"
    assert classify(valid_bin()) == "BIN"


def test_wrong_check_digit_is_rejected():
    number = valid_iin()
    broken = number[:11] + str((int(number[11]) + 1) % 10)
    assert classify(broken) is None


def test_impossible_birth_date_is_rejected():
    assert classify(make_number("90023030000")) is None  # 30 February


def test_only_standalone_twelve_digit_numbers_are_found():
    iin = valid_iin()
    text = f"ИИН {iin}, телефон 87011234567, счёт 1{iin}, номер 123456789012."
    found = find_identifiers(text)
    assert [item.number for item in found] == [iin]
    assert found[0].kind == "IIN"
