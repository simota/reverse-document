import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = (Path(__file__).resolve().parents[1] /
          "skills/reverse-document/scripts/inventory.py")


class MdxInventory(unittest.TestCase):
    def test_tracked_app_router_mdx_pages_are_screens(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            files = {
                "src/app/page.mdx": "# Home\n",
                "src/app/(public)/guide/page.mdx": "# Guide\n",
                "src/app/index/page.mdx": "# Index route\n",
                "src/app/@analytics/views/page.mdx": "# Analytics slot\n",
                "src/app/_private/page.mdx": "# Private\n",
                "src/app/@analytics/_private/deep/page.mdx": "# Nested private\n",
                "src/app/docs/page.mdx": "# Docs screen\n",
                "src/app/feed/(..)photo/[id]/page.mdx": "# Intercepted photo\n",
                "src/app/feed/(.)story/page.mdx": "# Intercepted story\n",
                "src/app/@modal/(...)login/page.mdx": "# Intercepted login\n",
                "src/app/photo/[id]/page.mdx": "# Photo\n",
                "src/app/account/page.tsx": "export default function Page() {}\n",
                "src/app/help/teampage.mdx": "# Not a route\n",
                "src/app/api/internal/page.mdx": "# Excluded API subtree\n",
                "docs/guide.mdx": "# Project documentation\n",
            }
            for name, content in files.items():
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            self.git(repo, "init", "-q")
            self.git(repo, "add", ".")
            self.git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
            (repo / "src/app/draft").mkdir()
            (repo / "src/app/draft/page.mdx").write_text("# Untracked\n", encoding="utf-8")

            run = subprocess.run([sys.executable, str(SCRIPT), str(repo)],
                                 check=True, capture_output=True, text=True)
            data = json.loads(run.stdout)
            self.assertEqual(
                {item["name"]: item["where"] for item in data["inventory"]
                 if item["kind"] == "screen"},
                {"/": "src/app/page.mdx:1",
                 "/guide": "src/app/(public)/guide/page.mdx:1",
                 "/index": "src/app/index/page.mdx:1",
                 "/views": "src/app/@analytics/views/page.mdx:1",
                 "/docs": "src/app/docs/page.mdx:1",
                 "/photo/[id]": "src/app/photo/[id]/page.mdx:1",
                 "/account": "src/app/account/page.tsx:1"},
            )
            self.assertEqual(data["meta"]["existing_docs"], ["docs/guide.mdx"])

    @staticmethod
    def git(repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
