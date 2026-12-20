import pytest

from app.ai.orchestration.wording import remove_unstated_currency as clean


@pytest.mark.parametrize("written, expected", [
    ("West has **$1,571,089.70**.", "West has **1,571,089.70**."),
    ("| Region | Total Amount (USD) |", "| Region | Total Amount |"),
    ("कुल **₹3,78,566.27** है", "कुल **3,78,566.27** है"),
    ("It is Rs. 500 in total", "It is 500 in total"),
    ("Total by month in USD:", "Total by month:"),
    ("It came to 500 dollars.", "It came to 500."),
])
def test_invented_currency_is_removed(written, expected):
    assert clean(written, 'total amount by region {"amount": 5}') == expected


def test_currency_in_the_data_or_question_stays():
    assert clean("It is $5", "SELECT SUM(amount_usd)") == "It is $5"
    assert clean("It is ₹5", "kitne rupaye?") == "It is ₹5"
    assert clean("The first 5 orders", "orders") == "The first 5 orders"
