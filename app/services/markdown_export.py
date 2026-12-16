from __future__ import annotations

import html
import re


def _inline(value: str) -> str:
    escaped = html.escape(value, quote=True)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    def link(match):
        label, url = match.group(1), html.unescape(match.group(2))
        if not re.match(r"^https?://", url, re.IGNORECASE):
            return label
        return f'<a href="{html.escape(url, quote=True)}" rel="noopener noreferrer">{label}</a>'
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, escaped)


def markdown_to_safe_html(markdown: str) -> str:
    """Render the supported Markdown subset with escaped text and safe links."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    output: list[str] = []
    paragraph: list[str] = []
    code: list[str] = []
    in_code = False
    in_list = False
    in_table = False
    def flush_paragraph():
        if paragraph:
            output.append("<p>" + " ".join(_inline(line) for line in paragraph) + "</p>")
            paragraph.clear()
    for line in lines:
        if line.strip().startswith("```"):
            flush_paragraph()
            if in_list:
                output.append("</ul>"); in_list = False
            if in_code:
                output.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
                code.clear()
            in_code = not in_code
            continue
        if in_code:
            code.append(line)
            continue
        if not line.strip():
            flush_paragraph()
            if in_list:
                output.append("</ul>"); in_list = False
            if in_table:
                output.append("</tbody></table>"); in_table = False
            continue
        if line.startswith("|") and line.endswith("|"):
            flush_paragraph()
            if in_list:
                output.append("</ul>"); in_list = False
            cells = [part.strip() for part in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                continue
            if not in_table:
                output.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                in_table = True
            else:
                output.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            output.append("</tbody></table>"); in_table = False
        if line.startswith("#"):
            flush_paragraph()
            if in_list: output.append("</ul>"); in_list = False
            match = re.match(r"^(#{1,6})\s+(.+)$", line)
            if match:
                level = len(match.group(1)); output.append(f"<h{level}>{_inline(match.group(2))}</h{level}>")
            else: paragraph.append(line)
        elif re.match(r"^\s*[-*+]\s+", line):
            flush_paragraph()
            if not in_list: output.append("<ul>"); in_list = True
            output.append("<li>" + _inline(re.sub(r"^\s*[-*+]\s+", "", line)) + "</li>")
        else:
            paragraph.append(line)
    flush_paragraph()
    if in_list: output.append("</ul>")
    if in_table: output.append("</tbody></table>")
    if in_code: output.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
    return "\n".join(output)
