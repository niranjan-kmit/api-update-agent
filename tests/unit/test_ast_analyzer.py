# tests/unit/test_ast_analyzer.py
from src.analysis.ast_analyzer import ASTAnalyzer

SOURCE = """
const charge = stripe.charges.create({ amount: 100 });
const other = stripe.paymentIntents.create({ amount: 100 });
"""

def test_find_matches_locates_matching_call_only():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.charges.create")

    assert len(matches) == 1
    assert matches[0].matched_text == "stripe.charges.create"
    assert matches[0].line == 1

def test_find_matches_returns_empty_when_no_match():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.refunds.create")

    assert matches == []
