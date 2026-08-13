# src/analysis/codemod.py
import difflib
from dataclasses import dataclass
from src.analysis.ast_analyzer import Match

@dataclass
class Codemod:
    patched_code: str
    diff: str
    applied_count: int

class CodemodGenerator:
    def generate(self, source_code: str, matches: list[Match], old_pattern: str, new_pattern: str) -> Codemod:
        if not matches:
            return Codemod(patched_code=source_code, diff="", applied_count=0)

        ordered = sorted(matches, key=lambda m: m.start_byte, reverse=True)
        source_bytes = source_code.encode("utf-8")
        new_bytes = new_pattern.encode("utf-8")

        patched_bytes = source_bytes
        for match in ordered:
            patched_bytes = patched_bytes[:match.start_byte] + new_bytes + patched_bytes[match.end_byte:]

        patched_code = patched_bytes.decode("utf-8")
        diff = "".join(
            difflib.unified_diff(
                source_code.splitlines(keepends=True),
                patched_code.splitlines(keepends=True),
                fromfile="before",
                tofile="after",
            )
        )

        return Codemod(patched_code=patched_code, diff=diff, applied_count=len(matches))
