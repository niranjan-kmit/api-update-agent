# tests/unit/test_codemod.py
from src.analysis.ast_analyzer import ASTAnalyzer
from src.analysis.codemod import CodemodGenerator

SOURCE = """const charge = stripe.charges.create({ amount: 100 });
const other = stripe.paymentIntents.create({ amount: 100 });
"""

def test_generate_replaces_only_matched_calls():
    analyzer = ASTAnalyzer()
    matches = analyzer.find_matches(SOURCE, "stripe.charges.create")

    generator = CodemodGenerator()
    codemod = generator.generate(SOURCE, matches, "stripe.charges.create", "stripe.paymentIntents.create")

    assert codemod.applied_count == 1
    assert "stripe.paymentIntents.create({ amount: 100 })" in codemod.patched_code
    assert codemod.patched_code.count("stripe.paymentIntents.create") == 2
    assert "-const charge = stripe.charges.create" in codemod.diff
    assert "+const charge = stripe.paymentIntents.create" in codemod.diff

def test_generate_with_no_matches_returns_unchanged_source():
    generator = CodemodGenerator()
    codemod = generator.generate(SOURCE, [], "stripe.refunds.create", "stripe.newRefunds.create")

    assert codemod.applied_count == 0
    assert codemod.patched_code == SOURCE
