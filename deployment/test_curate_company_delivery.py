"""独立临时Git仓库验证整理脚本；不需要项目依赖、模型或公司服务器。"""

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "curator", Path(__file__).with_name("curate_company_delivery.py")
)
curator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(curator)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="delivery-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.git("init", "-b", "develop")
        self.git("config", "user.name", "Delivery Test")
        self.git("config", "user.email", "delivery@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.put("src/datasheet_agent/config.py", "company = 1\n" + "\n" * 12 + "feature = 1\n")
        self.put("src/datasheet_agent/normalization/obsolete.py", "old = True\n")
        self.put(".env", "SECRET=company-placeholder\n")
        self.put("README.md", "leader README\n")
        self.put(".gitignore", "local-notes/\n")
        self.commit("公司基础")
        self.git("checkout", "-b", "development-history")
        self.put("src/datasheet_agent/agent/chat.py", "answer = 'new'\n")
        self.put("reports/intermediate.md", "history\n")
        self.commit("零碎开发提交")
        self.put("src/datasheet_agent/config.py", "company = 1\n" + "\n" * 12 + "feature = 2\n")
        (self.source / "src/datasheet_agent/normalization/obsolete.py").unlink()
        self.git("add", "src/datasheet_agent/config.py")
        self.put("src/datasheet_agent/extraction/service.py", "owner = 'yj'\n")
        self.put(".agents/skills/datasheet-reader/SKILL.md", "REST skill\n")
        self.put("doc/交付/README.md", "deliverable\n")
        self.put(".env", "SECRET=private-placeholder\n")
        self.put("local-notes/private.md", "personal\n")
        self.put("reports/untracked.json", "{}\n")
        # 公司远端已前进；用独立worktree模拟，原开发目录继续保持脏状态。
        self.company = self.root / "company"
        self.git("worktree", "add", str(self.company), "develop")
        self.put(
            "src/datasheet_agent/config.py",
            "company = 3\n" + "\n" * 12 + "feature = 1\n",
            root=self.company,
        )
        self.commit("公司新改动", root=self.company)
        self.target = self.root / "clean"
        self.archive = self.root / "archive"

    def git(self, *args, root=None, check=True):
        return subprocess.run(
            ["git", "-C", str(root or self.source), *args], capture_output=True, check=check
        )

    def put(self, path, content, root=None):
        file = (root or self.source) / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def commit(self, message, root=None):
        self.git("add", "-A", root=root)
        self.git("commit", "-m", message, root=root)

    def prepare(self):
        return curator.prepare(
            self.source, "develop", self.target, "feature/delivery", self.archive
        )

    def test_diverged_company_base_dirty_source_and_filtered_history(self):
        status = self.git("status", "--porcelain", "-z").stdout
        index = curator.index_hash(self.source)
        head = self.git("rev-parse", "HEAD").stdout
        plan = self.prepare()
        self.assertEqual(status, self.git("status", "--porcelain", "-z").stdout)
        self.assertEqual(index, curator.index_hash(self.source))
        self.assertEqual(head, self.git("rev-parse", "HEAD").stdout)
        self.assertEqual((self.source / ".env").read_text(), "SECRET=private-placeholder\n")
        for group in curator.GROUPS:
            curator.apply_group(self.archive / "plan.json", group)
            if self.git("diff", "--cached", "--quiet", root=self.target, check=False).returncode:
                self.git("commit", "-m", "交付：" + group, root=self.target)
        curator.audit(self.archive / "plan.json")
        config = (self.target / "src/datasheet_agent/config.py").read_text()
        self.assertIn("company = 3", config)
        self.assertIn("feature = 2", config)
        self.assertFalse((self.target / "src/datasheet_agent/normalization/obsolete.py").exists())
        self.assertTrue((self.target / "src/datasheet_agent/extraction/service.py").exists())
        self.assertEqual((self.target / ".env").read_text(), "SECRET=company-placeholder\n")
        self.assertEqual((self.target / "README.md").read_text(), "leader README\n")
        self.assertFalse((self.target / "reports").exists())
        self.assertFalse((self.target / "local-notes").exists())
        self.assertIn("reports/intermediate.md", plan["excluded"])
        self.assertNotIn(
            b"private-placeholder", b"".join(p.read_bytes() for p in self.archive.glob("*.patch"))
        )

    def test_conflict_stays_in_new_worktree_and_does_not_overwrite_company(self):
        self.put(
            "src/datasheet_agent/config.py",
            "company = 3\n" + "\n" * 12 + "feature = 9\n",
            root=self.company,
        )
        self.commit("公司同一行修改", root=self.company)
        self.prepare()
        with self.assertRaisesRegex(RuntimeError, "冲突"):
            curator.apply_group(self.archive / "plan.json", "core")
        self.assertTrue(self.git("ls-files", "--unmerged", root=self.target).stdout)
        self.assertIn("feature = 9", (self.company / "src/datasheet_agent/config.py").read_text())
        self.assertIn("feature = 2", (self.source / "src/datasheet_agent/config.py").read_text())

    def test_refuses_existing_destination(self):
        self.target.mkdir()
        self.put("keep.txt", "keep\n", root=self.target)
        with self.assertRaisesRegex(RuntimeError, "尚不存在"):
            self.prepare()
        self.assertEqual((self.target / "keep.txt").read_text(), "keep\n")

    def test_refuses_dirty_delivery_and_tampered_patch(self):
        self.prepare()
        self.put("scratch.txt", "do not overwrite\n", root=self.target)
        with self.assertRaisesRegex(RuntimeError, "不干净"):
            curator.apply_group(self.archive / "plan.json", "core")
        (self.target / "scratch.txt").unlink()
        with (self.archive / "core.patch").open("ab") as file:
            file.write(b"tampered")
        with self.assertRaisesRegex(RuntimeError, "指纹"):
            curator.apply_group(self.archive / "plan.json", "core")

    def test_audit_rejects_private_file_even_when_already_tracked_on_baseline(self):
        self.prepare()
        self.put(".env", "SECRET=must-not-deliver\n", root=self.target)
        self.commit("误提交配置", root=self.target)
        with self.assertRaisesRegex(RuntimeError, "白名单"):
            curator.audit(self.archive / "plan.json")


if __name__ == "__main__":
    unittest.main()
