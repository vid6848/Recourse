from faultlab.diagnose import Special, hard, named
from faultlab.scenarios import Settings, scenarios
from recourse.fault import parse

WINDOW = "window: { from: 2026-03-01T00:00:00Z, to: 2026-03-02T00:00:00Z }\n"
A, B, C = ("a" * 64, "b" * 64, "c" * 64)
SETTINGS = Settings(share=0.3, start=0.2, end=0.8, pay_periods=12, cutoff=0.6, seed=0)


def test_only_the_whole_cause_counts_as_named():
    income, _, cutoff, release, harmless = scenarios(SETTINGS, 0.5, A, B, C)
    for scenario in (income, cutoff, release):
        assert named([parse(scenario.fault + WINDOW)], scenario)
        assert not named([], scenario)
    assert not named([parse(income.fault.replace("12", "10") + WINDOW)], income)
    assert not named([parse(income.fault.replace("supplier: B", "supplier: A") + WINDOW)], income)
    assert not named([parse(cutoff.fault + WINDOW)], income)
    for nothing_wrong in (harmless, Special("Real change in applicants", "", A, 0.5)):
        assert named([], nothing_wrong)
        assert not named([parse(income.fault + WINDOW)], nothing_wrong)


def test_every_cause_must_be_named_and_nothing_else():
    two, currency, swap, _, planned = hard(SETTINGS, A)
    income, cutoff = (parse(cause + WINDOW) for cause in two.causes)
    assert named([cutoff, income], two)
    assert not named([income], two) and not named([income, cutoff, cutoff], two)
    assert named([parse(currency.causes[0].replace(str(1 / 6.9), "0.145") + WINDOW)], currency)
    assert named([parse(swap.causes[0].replace("income, loan_amount", "loan_amount, income") + WINDOW)], swap)
    assert named([], planned) and not named([cutoff], planned)
