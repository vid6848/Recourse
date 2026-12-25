from faultlab.diagnose import Campaign, named
from faultlab.scenarios import Settings, scenarios
from recourse.fault import parse

WINDOW = "window: { from: 2026-03-01T00:00:00Z, to: 2026-03-02T00:00:00Z }\n"
A, B, C = ("a" * 64, "b" * 64, "c" * 64)
SETTINGS = Settings(share=0.3, start=0.2, end=0.8, pay_periods=12, cutoff=0.6, seed=0)


def test_only_the_whole_cause_counts_as_named():
    income, _, cutoff, release, harmless = scenarios(SETTINGS, 0.5, A, B, C)
    for scenario in (income, cutoff, release):
        assert named(parse(scenario.fault + WINDOW), scenario)
        assert not named(None, scenario)
    assert not named(parse(income.fault.replace("12", "10") + WINDOW), income)
    assert not named(parse(income.fault.replace("supplier: B", "supplier: A") + WINDOW), income)
    assert not named(parse(cutoff.fault + WINDOW), income)
    for nothing_wrong in (harmless, Campaign("Real change in applicants", "", A, 0.5)):
        assert named(None, nothing_wrong)
        assert not named(parse(income.fault + WINDOW), nothing_wrong)
