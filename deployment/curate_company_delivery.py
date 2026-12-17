"""从完整开发工作树生成分模块三方补丁，在公司基线的新worktree中人工审阅提交。

Python 3.10+标准库；不联网、不提交、不推送，不修改原工作树或原暂存区。
"""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

GROUPS = ("core", "agent", "extraction", "evaluation", "skill", "docs")
DOCS = {
    "doc/LLM_Judge评分设计.md",
    "doc/参数抽取实现合入说明.md",
    "doc/参数抽取集成验证.md",
    "README.md",
}
SKILL_TOOLS = {"deployment/export_skill_openapi.py", "deployment/package_datasheet_skill.py"}


def git(root, *args, env=None, check=True):
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, env=env, check=False
    )
    if check and result.returncode:
        # 不输出文件内容或差异，避免错误日志泄露本地配置。
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip())
    return result


def value(root, *args):
    return git(root, *args).stdout.decode("utf-8").strip()


def names(root, *args):
    return {p.decode("utf-8") for p in git(root, *args).stdout.split(b"\0") if p}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def group_for(path):
    """白名单只接收交付代码、必要测试和选定说明；历史实验资料默认留在原目录。"""
    if path.startswith(".agents/skills/datasheet-reader/") or path in SKILL_TOOLS:
        return "skill"
    # 公司侧只接收评测口径说明与经典示例，其余验收 JSON/日志留在个人分支。
    final_report = path in {
        "reports/acceptance/company-release-2026-12-11/README.md",
        "reports/acceptance/company-release-2026-12-11/q017-judge.json",
        "reports/acceptance/company-release-2026-12-11/main-result-summary.json",
    }
    if path == "dataset/evaluation/production_challenge_24_20261211.json":
        return "evaluation"
    if path == "deployment/evaluate_workflow_case.py" or final_report:
        return "evaluation"
    if path in DOCS or path == ".env.example":
        return "docs"
    if path == "doc/mcp-tools.yaml":
        return "extraction"
    if path in {"pyproject.toml", "uv.lock", "Dockerfile"}:
        return "core"
    if path.startswith("resources/pdfmanual-to-markdown/"):
        if Path(path).suffix in {".py", ".md", ".yaml"}:
            return "core"
        return None
    prefix = "src/datasheet_agent/"
    if path.startswith(prefix):
        rest = path[len(prefix) :]
        if rest.startswith("agent/"):
            return "agent"
        if rest.startswith("evaluation/"):
            return "evaluation"
        if rest.startswith(("extraction/", "mcp/")) or rest in {"main.py", "api/parameters.py"}:
            return "extraction"
        if Path(path).suffix in {".py", ".typed"} or rest == "py.typed":
            return "core"
        return None
    if path.startswith("tests/"):
        if Path(path).suffix not in {".py", ".json", ".html", ".yaml", ".txt"}:
            return None
        if path.startswith("tests/evaluation/"):
            return "evaluation"
        if path.startswith(("tests/extraction/", "tests/mcp/")):
            return "extraction"
        name = Path(path).name
        if name == "test_datasheet_skill.py":
            return "skill"
        if any(
            s in name
            for s in (
                "field_",
                "review_",
                "grouped_review",
                "parallel_evidence",
                "strict_prompt",
                "agent_chat",
                "tool_input",
                "llm_reasoning",
            )
        ):
            return "agent"
        return "core"
    return None


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def index_hash(root):
    path = Path(value(root, "rev-parse", "--git-path", "index"))
    if not path.is_absolute():
        path = root / path
    return digest(path.read_bytes()) if path.exists() else None


def fingerprints(root, paths):
    result = {}
    for path in paths:
        file = root / path
        if file.is_symlink():
            raise RuntimeError(f"交付路径包含符号链接，请人工核验：{path}")
        if file.exists() and not file.is_file():
            raise RuntimeError(f"交付路径已变成目录，请人工核验：{path}")
        result[path] = digest(file.read_bytes()) if file.is_file() else None
    return result


def prepare(source, base_ref, dest, branch, archive):
    source, dest, archive = source.resolve(), dest.resolve(), archive.resolve()
    if source != Path(value(source, "rev-parse", "--show-toplevel")).resolve():
        raise RuntimeError("--source必须是Git工作树根目录")
    if names(source, "diff", "--name-only", "--diff-filter=U", "-z"):
        raise RuntimeError("原目录仍有未解决冲突，请先处理或使用正确的完整源码目录")
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply"):
        state = Path(value(source, "rev-parse", "--git-path", marker))
        if (state if state.is_absolute() else source / state).exists():
            raise RuntimeError(f"原目录正在合并/变基：{marker}；先完成原操作")
    for target in (dest, archive):
        if target.exists() or target.is_relative_to(source) or source.is_relative_to(target):
            raise RuntimeError("目标及归档必须是原目录之外、尚不存在的独立目录")
    if dest.is_relative_to(archive) or archive.is_relative_to(dest):
        raise RuntimeError("目标目录和归档目录不能互相嵌套")
    git(source, "check-ref-format", "--branch", branch)
    backup = branch + "-source-backup"
    for ref in (branch, backup):
        if (
            git(
                source, "show-ref", "--verify", "--quiet", "refs/heads/" + ref, check=False
            ).returncode
            == 0
        ):
            raise RuntimeError(f"分支已存在，请换一个名称：{ref}")
    head = value(source, "rev-parse", "HEAD")
    base = value(source, "rev-parse", "--verify", base_ref + "^{commit}")
    ancestors = value(source, "merge-base", "--all", head, base).splitlines()
    if len(ancestors) != 1:
        raise RuntimeError("需要唯一共同祖先；不要强行合并无关仓库历史")
    common = ancestors[0]
    tracked = names(source, "ls-files", "-z", "--cached")
    candidates = tracked | names(source, "ls-files", "-z", "--others", "--exclude-standard")
    candidates |= names(source, "ls-tree", "-r", "--name-only", "-z", common)
    selected = sorted(p for p in candidates if group_for(p))
    before = fingerprints(source, selected)
    original_index = index_hash(source)
    with tempfile.TemporaryDirectory(prefix="datasheet-delivery-") as temporary:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / "index"))
        git(source, "read-tree", head, env=env)
        # 独立index收集最终工作文件，包含未提交修改和未跟踪测试，绝不操作用户原暂存区。
        stageable = [p for p in selected if p in tracked or (source / p).is_file()]
        for start in range(0, len(stageable), 60):
            git(source, "add", "-A", "--", *stageable[start : start + 60], env=env)
        snapshot = git(source, "write-tree", env=env).stdout.decode().strip()
    if fingerprints(source, selected) != before or index_hash(source) != original_index:
        raise RuntimeError("整理时原文件或暂存区发生变化，请暂停编辑后重新生成")
    changed = names(source, "diff", "--name-only", "-z", common, snapshot)
    unassigned = sorted(p for p in changed if not group_for(p) and p.startswith(("src/", "tests/")))
    if unassigned:
        raise RuntimeError("存在未分组源码/测试，请先人工补齐规则：" + ", ".join(unassigned))
    archive.mkdir(parents=True)
    plan = {
        "version": 1,
        "source": str(source),
        "source_head": head,
        "base_ref": base_ref,
        "base": base,
        "common_base": common,
        "snapshot_tree": snapshot,
        "target": str(dest),
        "branch": branch,
        "source_backup_branch": backup,
        "excluded": sorted(p for p in changed if not group_for(p)),
        "groups": {},
    }
    for group in GROUPS:
        files = sorted(p for p in changed if group_for(p) == group)
        patch = (
            git(
                source,
                "diff",
                "--binary",
                "--full-index",
                "--no-renames",
                "--no-ext-diff",
                "--no-textconv",
                common,
                snapshot,
                "--",
                *files,
            ).stdout
            if files
            else b""
        )
        path = archive / (group + ".patch")
        path.write_bytes(patch)
        plan["groups"][group] = {"files": files, "patch": path.name, "sha256": digest(patch)}
    # 保存tree锚点，避免只有未提交文件的补丁依赖对象在日后被Git垃圾回收。
    git(source, "update-ref", "refs/delivery-snapshots/" + branch, snapshot)
    git(source, "branch", backup, head)
    git(source, "worktree", "add", "-b", branch, str(dest), base)
    write_json(archive / "plan.json", plan)
    return plan


def load_plan(path):
    return json.loads(path.read_text(encoding="utf-8"))


def apply_group(path, group):
    plan = load_plan(path)
    target = Path(plan["target"])
    if value(target, "rev-parse", "--abbrev-ref", "HEAD") != plan["branch"]:
        raise RuntimeError("交付目录分支已切换，请先人工检查")
    git(target, "merge-base", "--is-ancestor", plan["base"], "HEAD")
    if value(target, "status", "--porcelain"):
        raise RuntimeError("交付目录不干净；请先检查并提交上一组，或解决冲突")
    entry = plan["groups"][group]
    patch = path.parent / entry["patch"]
    if digest(patch.read_bytes()) != entry["sha256"]:
        raise RuntimeError("补丁指纹不一致，请停止导入并检查文件")
    if not entry["files"]:
        print(group + "：没有需要导入的差异")
        return
    # 三方应用会保留公司develop的新修改；冲突留在新工作树，交给人审，不强选任何一方。
    result = git(target, "apply", "--3way", "--index", str(patch.resolve()), check=False)
    if result.returncode:
        raise RuntimeError(
            "该组应用失败或有冲突，请在交付目录检查git status；原目录未改动。\n"
            + result.stderr.decode("utf-8", errors="replace")
        )
    print(f"{group}：已暂存，请git diff --cached检查，再人工git commit；没有自动提交")


def audit(path):
    plan = load_plan(path)
    target = Path(plan["target"])
    git(target, "merge-base", "--is-ancestor", plan["base"], "HEAD")
    if value(target, "status", "--porcelain"):
        raise RuntimeError("交付目录有未提交文件或冲突")
    files = names(target, "diff", "--name-only", "-z", plan["base"], "HEAD")
    forbidden = sorted(p for p in files if not group_for(p))
    if forbidden:
        raise RuntimeError("发现交付白名单以外的改动：" + ", ".join(forbidden))
    commits = value(target, "rev-list", "--parents", plan["base"] + "..HEAD").splitlines()
    if any(len(line.split()) != 2 for line in commits):
        raise RuntimeError("交付历史包含合并提交，请人工确认没有带入开发历史")
    expected = set().union(*(set(g["files"]) for g in plan["groups"].values()))
    missing = sorted(expected - files)
    # 被公司新基线提前实现、三方冲突中保留公司实现的文件可能没有新增差异，必须人工说明。
    print(
        json.dumps(
            {
                "commits": len(commits),
                "changed_files": len(files),
                "expected_without_new_diff_review": missing,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(value(target, "log", "--oneline", plan["base"] + "..HEAD"))
    if missing:
        raise RuntimeError("上述预期文件没有新增差异；核对是否漏组，或已被公司基线实现")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare")
    prepare_parser.add_argument("--source", type=Path, default=Path.cwd())
    prepare_parser.add_argument("--base-ref", required=True)
    prepare_parser.add_argument("--dest", type=Path, required=True)
    prepare_parser.add_argument("--archive", type=Path, required=True)
    prepare_parser.add_argument("--branch", required=True)
    for command in ("apply", "audit"):
        sub = commands.add_parser(command)
        sub.add_argument("--plan", type=Path, required=True)
        if command == "apply":
            sub.add_argument("--group", choices=GROUPS, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    try:
        if command == "prepare":
            plan = prepare(**args)
            print(
                json.dumps(
                    {
                        "target": plan["target"],
                        "groups": {g: len(v["files"]) for g, v in plan["groups"].items()},
                        "excluded_files": len(plan["excluded"]),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif command == "apply":
            apply_group(args["plan"], args["group"])
        else:
            audit(args["plan"])
    except (RuntimeError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
