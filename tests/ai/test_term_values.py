from datetime import date
from decimal import Decimal

import pytest

from app.services.ai.term_values import (
    dates_in, digit_numbers, normalize_unit, parse_date, parse_number, words_to_numbers,
)


@pytest.mark.parametrize("text, expected", [
    ("1 000 000 (один миллион) тенге", "1000000"),
    ("1 250 000,00", "1250000"),
    ("1.250.000,00", "1250000"),
    ("1,250,000.00", "1250000"),
    ("300 000-00 тг.", "300000"),
    ("87 500.00 KZT", "87500"),
    ("0,1% (ноль целых одна десятая процента)", "0.1"),
    ("0.1 %", "0.1"),
    ("30 (тридцать)", "30"),
    ("тридцати", "30"),
    ("триста тысяч тенге", "300000"),
    ("екі миллион төрт жүз мың", "2400000"),
])
def test_parse_number_handles_contract_formats(text, expected):
    assert parse_number(text) == Decimal(expected)


@pytest.mark.parametrize("text, expected", [
    ("ноль целых пять десятых процента", Decimal("0.5")),
    ("одна десятая процента", Decimal("0.1")),
    ("сорок восемь миллионов семьсот шестьдесят тысяч", Decimal("48760000")),
    ("бес миллион жеті жүз елу мың", Decimal("5750000")),
    ("он бес жұмыс күні", Decimal("15")),
    ("Один миллион двести пятьдесят тысяч тенге 00 тиын", Decimal("1250000")),
])
def test_words_to_numbers_ru_and_kk(text, expected):
    assert expected in words_to_numbers(text)


def test_words_to_numbers_ignores_plain_words():
    assert words_to_numbers("Поставщик обязуется поставить товар") == []


def test_digit_numbers_keeps_separate_values():
    assert digit_numbers("НДС 12%: 133 928,57 тенге") == [Decimal("12"), Decimal("133928.57")]


@pytest.mark.parametrize("text, expected", [
    ("«15» марта 2024 г.", date(2024, 3, 15)),
    ("2024 жылғы 5 ақпан", date(2024, 2, 5)),
    ("2024 жылғы 31 желтоқсанға дейін", date(2024, 12, 31)),
    ("2024 жылғы 5 маусымдағы № 77", date(2024, 6, 5)),
    ("05.02.2024 ж.", date(2024, 2, 5)),
    ("Оплатить до 16.04.25", date(2025, 4, 16)),
    ("Дата: 2024-11-05", date(2024, 11, 5)),
    ("delivery on 1 April 2026", date(2026, 4, 1)),
])
def test_dates_in_ru_kk_and_numeric_formats(text, expected):
    assert dates_in(text) == [expected]


def test_parse_date_rejects_impossible_dates():
    assert parse_date("31.02.2024") is None
    assert parse_date("не указано") is None


@pytest.mark.parametrize("key, unit, expected", [
    ("total_amount", "тенге", "KZT"), ("total_amount", "теңге", "KZT"), ("total_amount", "тг.", "KZT"),
    ("total_amount", "kzt", "KZT"), ("total_amount", "USD", "USD"), ("total_amount", "", ""),
    ("payment_term_days", "календарных дней", "days"), ("penalty_rate_percent_per_day", "процента", "%"),
    ("contract_date", "date", ""),
])
def test_normalize_unit(key, unit, expected):
    assert normalize_unit(key, unit) == expected
