import json
import os
from src.analysis.ast_analyzer import ASTAnalyzer
from src.analysis.codemod import CodemodGenerator

def main() -> None:
    old_pattern = os.environ["OLD_PATTERN"]
    new_pattern = os.environ["NEW_PATTERN"]
    target_file = os.environ["TARGET_FILE"]
    repo_root = "/workspace/repo"
    file_path = os.path.join(repo_root, target_file)

    result = {"matches": [], "codemod": None, "file_path": target_file, "error": None}

    try:
        with open(file_path, "r") as f:
            source_code = f.read()

        analyzer = ASTAnalyzer()
        matches = analyzer.find_matches(source_code, old_pattern)
        result["matches"] = [
            {"line": m.line, "column": m.column, "matched_text": m.matched_text}
            for m in matches
        ]

        if matches:
            generator = CodemodGenerator()
            codemod = generator.generate(source_code, matches, old_pattern, new_pattern)
            result["codemod"] = {
                "patched_code": codemod.patched_code,
                "diff": codemod.diff,
                "applied_count": codemod.applied_count,
            }
    except Exception as exc:  # sandbox result must always be valid JSON, even on error
        result["error"] = str(exc)

    print(json.dumps(result))

if __name__ == "__main__":
    main()
