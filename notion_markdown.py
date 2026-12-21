"""Notion Markdown 원문을 보존하면서 로컬 Markdown 사본을 만든다."""
import hashlib
import html
import re
import textwrap
from collections import Counter

FENCE = re.compile(r"^\s*```")
MEDIA = re.compile(r'<(image|file|pdf|audio|video)\b[^>]*?\bsource="([^"]+)"[^>]*>')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def code_blocks(body):
    blocks, lines = [], None
    for line in body.splitlines():
        if FENCE.match(line):
            if lines is None:
                lines = []
            else:
                blocks.append("\n".join(lines))
                lines = None
        elif lines is not None:
            lines.append(line)
    if lines is not None:
        raise ValueError("닫히지 않은 코드 블록이 있습니다.")
    return blocks


def media_refs(body):
    refs = {}
    in_code = False
    for line in body.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        elif not in_code:
            for kind, ref in MEDIA.findall(line):
                refs[ref] = kind
    return refs


def inline(line):
    # 코드 블록은 이 함수를 거치지 않는다.
    line = re.sub(r"</?span(?: [^>]*)?>", "", line)
    line = re.sub(r"<code>(.*?)</code>", lambda m: "`" + html.unescape(m[1]) + "`", line)
    for tag, marker in [("b", "**"), ("i", "*"), ("s", "~~")]:
        line = line.replace(f"<{tag}>", marker).replace(f"</{tag}>", marker)
    return line


def render(title, body, files):
    output = ["# " + title, ""]
    prefix = ""
    in_code = False
    for line in body.splitlines():
        if FENCE.match(line):
            in_code = not in_code
            output.append(line)
            continue
        if in_code:
            output.append(line)
            continue

        tag = line.strip()
        heading = re.fullmatch(r'<toggle heading="h([1-6])">', tag)
        if heading or tag == "<toggle>":
            prefix = "#" * int(heading[1]) + " " if heading else "- "
            continue
        if tag in ("</toggle>", "<p />"):
            output.append("")
            continue
        if re.fullmatch(r"<callout[^>]*>", tag):
            icon = re.search(r'icon="([^"]*)"', tag)
            output.extend(["<aside>", icon[1] if icon else "", ""])
            continue
        if tag == "</callout>":
            output.append("</aside>")
            continue
        if tag in ("<quote>", "</quote>"):
            output.append(tag.replace("quote", "blockquote"))
            continue

        def link(match):
            path = files.get(match[2])
            if path is None:
                return match[0]
            mark = "!" if match[1] == "image" else ""
            return f"{mark}[{path}]({path})"

        line = MEDIA.sub(link, line)
        line = re.sub(r"</(image|file|audio|video|pdf)>", "", line)
        line = inline(line)
        if prefix and line.strip():
            line, prefix = prefix + line.strip(), ""
        output.append(line)

    result = "\n".join(output).rstrip() + "\n"
    if code_blocks(result) != code_blocks(body):
        raise ValueError("Markdown 변환 중 코드가 달라졌습니다.")
    for path in files.values():
        if f"]({path})" not in result:
            raise ValueError("첨부파일 링크를 확인하세요.")
    return result


def compare_original(old, new, images):
    """파일명과 외부 들여쓰기를 제외한 코드, 이미지 바이트와 제목을 비교한다."""
    before = old.read_text(encoding="utf-8")
    def codes(body):
        return Counter(textwrap.dedent(c).strip() for c in code_blocks(body))
    def headings(body):
        return [re.sub(r"[*\\]", "", line).strip() for line in body.splitlines()
                if re.match(r"^#{3,4} ", line)]
    old_codes, new_codes = codes(before), codes(new)
    old_images = Counter(digest(p.read_bytes()) for p in old.parent.iterdir()
                         if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"})
    new_images = Counter(img["sha256"] for img in images if img["kind"] == "image")
    return {
        "markdown_identical": before == new,
        "headings_identical": headings(before) == headings(new),
        "old_code": old_codes.total(), "new_code": new_codes.total(),
        "matching_code": (old_codes & new_codes).total(),
        "code_differences": [
            {"block": i, "only_emphasis_markers": textwrap.dedent(a).strip().replace("**", "") == textwrap.dedent(b).strip().replace("**", "")}
            for i, (a, b) in enumerate(zip(code_blocks(before), code_blocks(new)), 1)
            if textwrap.dedent(a).strip() != textwrap.dedent(b).strip()
        ],
        "old_images": old_images.total(), "new_images": new_images.total(),
        "matching_images": (old_images & new_images).total(),
    }
