# src/analysis/ast_analyzer.py
from dataclasses import dataclass
from tree_sitter_language_pack import get_parser

@dataclass
class Match:
    line: int
    column: int
    matched_text: str
    start_byte: int
    end_byte: int

class ASTAnalyzer:
    def __init__(self):
        self._parser = get_parser("javascript")

    def find_matches(self, source_code: str, old_pattern: str) -> list[Match]:
        source_bytes = source_code.encode("utf-8")
        tree = self._parser.parse(source_bytes)
        matches: list[Match] = []
        self._walk(tree.root_node, source_bytes, old_pattern, matches)
        return matches

    def _walk(self, node, source_bytes: bytes, old_pattern: str, matches: list[Match]) -> None:
        if node.type == "call_expression":
            callee = node.child_by_field_name("function")
            if callee is not None:
                text = source_bytes[callee.start_byte:callee.end_byte].decode("utf-8")
                if text == old_pattern:
                    row, column = callee.start_point
                    matches.append(
                        Match(
                            line=row + 1,
                            column=column,
                            matched_text=text,
                            start_byte=callee.start_byte,
                            end_byte=callee.end_byte,
                        )
                    )
        for child in node.children:
            self._walk(child, source_bytes, old_pattern, matches)
