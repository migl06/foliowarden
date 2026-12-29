"""No relative link in a Markdown file of the repository leads nowhere."""
import os
import re
import subprocess
import unittest
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r"\]\(<?([^)\s>]+)|(?:href|src)=\"([^\"]+)\"|^\[[^\]]+\]:\s+(\S+)", re.M)
CODE = re.compile(r"^ *(```|~~~).*?^ *\1 *$|`[^`\n]*`", re.M | re.S)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def anchors(path):
    """The heading anchors as GitHub writes them."""
    seen, out = {}, set()
    text = re.sub(r"^ *(```|~~~).*?^ *\1 *$", "", read(path), flags=re.M | re.S)
    for title in re.findall(r"^#{1,6} +(.+?) *$", text, re.M):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title).lower()
        slug = re.sub(r"[^\w\- ]", "", title).replace(" ", "-")
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        out.add(f"{slug}-{n}" if n else slug)
    return out


def broken(name):
    path = os.path.join(ROOT, name)
    for match in LINK.finditer(CODE.sub("", read(path))):
        link = next(filter(None, match.groups()))
        if re.match(r"[a-z][a-z0-9+.-]*:|//", link, re.I):
            continue
        file, _, anchor = link.partition("#")
        target = os.path.normpath(os.path.join(os.path.dirname(path), unquote(file))) if file else path
        if not os.path.exists(target) or anchor and target.endswith(".md") and unquote(anchor) not in anchors(target):
            yield f"{name}: {link}"


def broken_on_the_site(name):
    """Files and anchors the project page names, also files of this repository on GitHub."""
    path = os.path.join(ROOT, name)
    html = read(path)
    for link in re.findall(r'(?:href|src|srcset)="([^"]+)"', html):
        repo = re.match(r"https://github\.com/migl06/foliowarden/blob/main/(.+)", link)
        if not repo and re.match(r"[a-z][a-z0-9+.-]*:|//", link, re.I):
            continue
        file, _, anchor = (repo[1] if repo else link).partition("#")
        target = os.path.normpath(os.path.join(ROOT if repo else os.path.dirname(path), file)) if file else path
        if not os.path.exists(target):
            yield f"{name}: {link}"
        elif anchor and target.endswith(".md") and anchor not in anchors(target):
            yield f"{name}: {link}"
        elif anchor and target.endswith(".html") and f'id="{anchor}"' not in read(target):
            yield f"{name}: {link}"


class DocLinks(unittest.TestCase):
    def test_links_of_the_project_page_lead_somewhere(self):
        self.assertEqual([hit for n in ("site/index.html", "site/de/index.html") for hit in broken_on_the_site(n)], [])

    def test_relative_links_lead_somewhere(self):
        names = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.md"],
                               cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
        names = [n for n in names if n and os.path.exists(os.path.join(ROOT, n))]
        self.assertIn("README.md", names)
        self.assertEqual([hit for n in names for hit in broken(n)], [])


if __name__ == "__main__":
    unittest.main()
